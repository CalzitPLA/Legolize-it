"""Legolize it from the command line: an STL/STEP in, bricks out.

    python3 -m lego_engine part.step --studs 24 --unit plate --shapes all --special --out DIR --stl layers --fcstd \
        --manual

writes DIR/result.json (settings, placement, grid, every brick and piece, colours, numbers) and, if asked, the STL
stack (DIR/stl/, lego_engine.export_stl), the FreeCAD document (DIR/<part>.FCStd, coloured, with its sheet of
dimensions and the stacking check) and the building manual (DIR/manual/manual.tex and .pdf). Prints a summary.

--cheapest picks per colour the brick sizes whose BlueBrixx order costs least at the same grid, --order writes the
order list (DIR/order/: LaTeX, PDF, Markdown, CSV) - both price with the shop's catalogue (lego_engine.shop: the
snapshot that comes with Legolize it, or an own `python3 -m lego_engine.shop crawl` for current prices).
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import List

from .export_stl import MODES as STL_MODES
from .mesh_io import UP_AXES
from .palette import FADES, MODES as COLOUR_MODES, NAMES as COLOUR_NAMES
from .pipeline import LegoSettings, Legolizer, default_out_dir
from .details import parse_details
from .shapes import FAMILIES, parse_families
from .system import DEFAULT_SIZES, UNITS, BrickSystem, parse_sizes
from .voxelize import THIN_MODES


def build_parser() -> argparse.ArgumentParser:
    from .catalogues import CATALOGUES, NOTICE
    links = "; ".join(f"{c.label}: {c.url}" for c in CATALOGUES.values() if c.url)
    ap = argparse.ArgumentParser(prog="legolize-it", description=__doc__.split("\n\n")[0],
                                 epilog=f"{NOTICE} ({links})")
    ap.add_argument("input", help="the part: .stl or .step/.stp (also .obj/.ply/.off/.3mf/.glb)")
    size = ap.add_mutually_exclusive_group()
    size.add_argument("--studs", type=float, default=None, help="studs along the longest side (default 16)")
    size.add_argument("--scale", type=float, default=None, help="scale factor instead (1 = the part's mm at real size)")
    ap.add_argument("--up", choices=UP_AXES, default="z", help="the part's up axis (default z)")
    ap.add_argument("--unit", choices=UNITS, default="brick", help="layer height: brick (9.6 mm) or plate (3.2 mm)")
    ap.add_argument("--threshold", type=float, default=0.5, help="share of material a cell needs (default 0.5)")
    ap.add_argument("--samples", type=int, default=3, help="sub-samples per cell and axis (default 3)")
    ap.add_argument("--shell", type=int, default=0, help="hollow: keep a shell this many cells thick (0 = solid)")
    ap.add_argument("--thin-walls", nargs="?", choices=THIN_MODES, default="auto", const="all",
                    help="auto (default): surface cells where the material is too thin to fill any cell (sheet metal, "
                         "profiles); all (or the bare flag): every cell the surface passes; off")
    ap.add_argument("--sizes", default=None, help="brick sizes, e.g. 1x2,2x4 (default: "
                    + ",".join(f"{a}x{b}" for a, b in DEFAULT_SIZES) + ", or the range's)")
    ap.add_argument("--range", choices=("standard", "lego", "bluebrixx", "leocad"), default=None, dest="parts_range",
                    help="the parts' range: standard (every part, to print), lego (what LEGO sells single), "
                         "bluebrixx (the brick and plate sizes of its part packs), leocad (the parts LeoCAD's library "
                         "has - the whole catalogue: python3 -m lego_engine.ldraw_catalogue) - sizes and parts "
                         "outside it are left out (lego_engine.catalogues)")
    ap.add_argument("--parts-off", default="none", help="single parts to leave out, e.g. gear_24,tile_2x6,bar_7,2x3 "
                    "(--list-parts)")
    ap.add_argument("--list-parts", action="store_true", help="list every part's id (and which ranges have it), "
                    "then quit")
    ap.add_argument("--max-length", type=int, default=8, help="longest brick in studs (0 = no limit)")
    ap.add_argument("--interlock", type=float, default=1.5, help="layout: reward for bricks spanning bricks below")
    ap.add_argument("--deflection", type=float, default=0.05, help="STEP tessellation, mm")
    ap.add_argument("--no-snap", action="store_true", help="colours from the input as they are (not brick colours)")
    ap.add_argument("--system-json", default=None, help="brick system sizes as JSON (lego_engine.system.BrickSystem)")
    ap.add_argument("--shapes", default="none",
                    help=f"shaped pieces where they fit better than bricks: a list of {', '.join(FAMILIES)}, or all, "
                         "or none (default)")
    ap.add_argument("--style", choices=("exact", "artsy"), default="exact",
                    help="exact (default): as close to the part as the cells allow; artsy: built with craft - round "
                         "bodies as parts on an axle, small details printed, mirror symmetry, round and curved pieces "
                         "and the details (lego_engine.artsy)")
    ap.add_argument("--artsy-symmetry", choices=("auto", "off"), default="auto",
                    help="--style artsy: mirror planes where the part nearly has them (auto) or none")
    ap.add_argument("--no-artsy-axles", action="store_true", help="--style artsy: no axle stacks")
    ap.add_argument("--no-artsy-printed", action="store_true", help="--style artsy: no printed detail pieces")
    ap.add_argument("--details", default="none",
                    help="parts for a set-like look (lego_engine.details): a list of tiles (smooth tops, plate layers), "
                         "rods (round 1x1 columns), bars (on clips, for free-standing runs), flowers (flower and leaf "
                         "plates on blossoms and leaves, by colour - for plants), or all (tiles, rods, bars), or none "
                         "(default)")
    ap.add_argument("--special", nargs="?", type=float, const=0.3, default=None, metavar="TOL",
                    help="special pieces (the input's exact shape) where the best brick or piece leaves more than TOL "
                         "of a cell wrong (the bare flag: 0.3)")
    ap.add_argument("--colours", choices=COLOUR_MODES, default="auto",
                    help="brick colours (default auto: the input's colours if it has any, else by size)")
    ap.add_argument("--fade", choices=list(FADES), default="sunset", help="--colours fade: the gradient")
    ap.add_argument("--single", choices=COLOUR_NAMES, default="red", help="--colours single: the colour")
    ap.add_argument("--pitch", type=float, default=None, help="stud pitch in mm (default 8.0)")
    ap.add_argument("--stud-play", "--socket-clearance", dest="socket_clearance", type=float, default=None,
                    help="radial play of a stud in what receives it - sockets, walls, tubes, posts (mm, 0.15)")
    ap.add_argument("--out", default=None, help="output directory (default ~/legolize_results/<part>/<time>)")
    ap.add_argument("--stl", choices=STL_MODES + ("none",), default="none", help="write the STL stack")
    ap.add_argument("--hollow-bricks", action=argparse.BooleanOptionalAction, default=True,
                    help="--stl bricks: hollow underside with tubes (default on)")
    ap.add_argument("--fcstd", action="store_true", help="write the FreeCAD document (needs freecadcmd)")
    ap.add_argument("--no-input", action="store_true", help="--fcstd: leave the input out of the document")
    ap.add_argument("--solid-fc", action="store_true", help="--fcstd: solid bricks with sockets, not hollow ones")
    ap.add_argument("--manual", action="store_true", help="write the building manual (LaTeX, and its PDF)")
    ap.add_argument("--no-pdf", action="store_true", help="--manual: LaTeX only, do not run pdflatex")
    ap.add_argument("--png", default=None, help="render a picture of the result (needs VTK; offscreen)")
    ap.add_argument("--server", default=None, metavar="HOST",
                    help="run on a server over ssh (legolize-it server add HOST PATH); the results come back to --out")
    ap.add_argument("--cheapest", action="store_true",
                    help="the brick catalogue with the cheapest BlueBrixx order at this grid (lego_engine.shop)")
    ap.add_argument("--max-parts", type=int, default=None, help="--cheapest: at most this many parts")
    ap.add_argument("--recolour", default=None, metavar="MAP",
                    help="build colours in others: 'white:light_bluish_grey,dark_blue:dark_bluish_grey' (palette names)")
    ap.add_argument("--colour-sizes", default=None, metavar="SPEC",
                    help="brick sizes per colour, e.g. 'white:2x4,1x2;red:1x2' (--cheapest picks them; others: --sizes)")
    ap.add_argument("--order", nargs="?", choices=("de", "en"), const="de", default=None,
                    help="write the BlueBrixx order list (DIR/order/), German (default) or English")
    ap.add_argument("--catalogue", default=None,
                    help="the shop's catalogue (default: an own crawl in ~/.cache/legolize/bluebrixx/, else the snapshot)")
    ap.add_argument("--quiet", action="store_true")
    return ap


def settings_from_args(args) -> LegoSettings:
    system = BrickSystem.from_dict(json.loads(args.system_json)) if args.system_json else BrickSystem()
    if args.pitch:
        system = replace(system, pitch=args.pitch)
    if args.socket_clearance is not None:
        system = replace(system, socket_clearance=args.socket_clearance)
    mode, size = ("scale", args.scale) if args.scale is not None else ("studs", args.studs or 16.0)
    from .catalogues import parse_parts, restrict
    off = parse_parts(args.parts_off)
    sizes = None if args.sizes is None else tuple(tuple(sorted(s)) for s in parse_sizes(args.sizes))
    if args.parts_range:
        in_range, parts_off = restrict(args.parts_range, args.unit, off)
        sizes = in_range if sizes is None else tuple(s for s in sizes if s in in_range) or ((1, 1),)
    else:
        sizes, parts_off = sizes or DEFAULT_SIZES, off
    return LegoSettings(input=str(Path(args.input).resolve()), up=args.up, size_mode=mode, size=size, unit=args.unit,
                        threshold=args.threshold, samples=args.samples, shell=args.shell, thin_walls=args.thin_walls,
                        sizes=sizes, max_length=args.max_length, colour_mode=args.colours,
                        parts_range=args.parts_range or "standard", parts_off=parts_off,
                        fade=args.fade, single_colour=args.single, shapes=parse_families(args.shapes),
                        details=parse_details(args.details), style=args.style,
                        artsy_symmetry=args.artsy_symmetry, artsy_axles=not args.no_artsy_axles,
                        artsy_printed=not args.no_artsy_printed,
                        special=args.special is not None,
                        special_tolerance=0.3 if args.special is None else args.special,
                        bridge_weight=args.interlock, deflection=args.deflection, snap_colours=not args.no_snap,
                        system=system, colour_sizes=parse_colour_sizes(args.colour_sizes),
                        recolour=parse_recolour(args.recolour))


def parse_recolour(spec) -> tuple:
    """'white:light_bluish_grey,dark_blue:dark_bluish_grey' -> (('dark_blue', 'dark_bluish_grey'), ('white', ...))."""
    if not spec:
        return ()
    pairs = [p.split(":", 1) for p in spec.split(",") if p.strip()]
    for src, dst in pairs:
        if src.strip() not in COLOUR_NAMES or dst.strip() not in COLOUR_NAMES:
            raise SystemExit(f"--recolour: {src}:{dst} - palette names are {', '.join(COLOUR_NAMES)}")
    return tuple(sorted((a.strip(), b.strip()) for a, b in pairs))


def parse_colour_sizes(spec) -> tuple:
    """'white:2x4,1x2;red:1x2' -> (('red', ((1, 2),)), ('white', ((2, 4), (1, 2))))."""
    if not spec:
        return ()
    out = []
    for part in spec.split(";"):
        if part.strip():
            name, _, sizes = part.partition(":")
            out.append((name.strip(), parse_sizes(sizes)))
    return tuple(sorted(out))


def format_colour_sizes(cs) -> str:
    return ";".join(f"{c}:" + ",".join(f"{a}x{b}" for a, b in sz) for c, sz in cs)


def settings_args(s: LegoSettings) -> List[str]:
    """The command-line arguments (without the input) that give the settings `s` - for a run on a server."""
    out = ["--studs" if s.size_mode == "studs" else "--scale", repr(float(s.size)), "--up", s.up, "--unit", s.unit,
           "--threshold", repr(float(s.threshold)), "--samples", str(s.samples), "--shell", str(s.shell),
           "--thin-walls", s.thin_walls, "--sizes", ",".join(f"{a}x{b}" for a, b in s.sizes),
           "--max-length", str(s.max_length), "--interlock", repr(float(s.bridge_weight)),
           "--deflection", repr(float(s.deflection)), "--colours", s.colour_mode, "--fade", s.fade,
           "--single", s.single_colour, "--shapes", ",".join(s.shapes) or "none",
           "--details", ",".join(s.details) or "none", "--style", s.style,
           "--artsy-symmetry", s.artsy_symmetry, "--range", s.parts_range,
           "--parts-off", ",".join(s.parts_off) or "none",
           "--system-json", json.dumps(s.system.to_dict(), separators=(",", ":"))]
    if s.special:
        out += ["--special", repr(float(s.special_tolerance))]
    if not s.artsy_axles:
        out.append("--no-artsy-axles")
    if not s.artsy_printed:
        out.append("--no-artsy-printed")
    if not s.snap_colours:
        out.append("--no-snap")
    if s.colour_sizes:
        out += ["--colour-sizes", format_colour_sizes(s.colour_sizes)]
    if s.recolour:
        out += ["--recolour", ",".join(f"{a}:{b}" for a, b in s.recolour)]
    return out


def _without(argv: List[str], option: str, value: bool = True) -> List[str]:
    out, skip = [], False
    for a in argv:
        if skip:
            skip = False
            continue
        if a == option:
            skip = value
            continue
        if a.startswith(option + "="):
            continue
        out.append(a)
    return out


def main_remote(args, argv: List[str], say) -> int:
    """The same run on a server (lego_engine.remote): the input goes there, the results come back to --out."""
    from .remote import run_cli
    out = Path(args.out) if args.out else default_out_dir(settings_from_args(args))
    rest = _without(_without(_without(argv, "--server"), "--out"), "--png")
    rest.remove(args.input)
    summary = run_cli(args.server, args.input, rest, out, progress=say)
    if args.png:                                   # the picture is drawn here (the same settings, laid again here)
        from lego_gui.scene import render_png
        summary["png"] = str(render_png(Legolizer(say).run(settings_from_args(args)), args.png))
    print(json.dumps(summary, indent=1))
    return 0 if "error" not in summary else 2


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    raw = sys.argv[1:] if argv is None else list(argv)
    if "--list-parts" in raw:                                  # no part needed
        from .catalogues import CATALOGUES, GROUPS, NOTICE, available
        unit = raw[raw.index("--unit") + 1] if "--unit" in raw else "brick"
        have = {n: available(n, unit) for n in CATALOGUES if n != "standard"}
        print(f"every part ({unit}s); the columns: in the range of " + ", ".join(CATALOGUES[n].label for n in have))
        for group, items in GROUPS(unit):
            print(f"\n{group}")
            for pid, label in items:
                marks = "  ".join(("x" if pid in have[n] else "-").center(len(CATALOGUES[n].label)) for n in have)
                print(f"  {pid:24s} {label:44s} {marks}")
        print("\n" + NOTICE)
        for c in CATALOGUES.values():
            if c.url:
                print(f"  {c.label}: {c.url}")
        return 0
    args = build_parser().parse_args(argv)
    say = (lambda _t: None) if args.quiet else (lambda t: print(t, file=sys.stderr))
    if args.server:
        if args.cheapest or args.order:
            print("--cheapest and --order run here (they need the shop's catalogue): not with --server", file=sys.stderr)
            return 2
        return main_remote(args, argv, say)
    settings = settings_from_args(args)
    legolizer = Legolizer(say)
    catalogue = None
    if args.cheapest or args.order:
        from .shop import Catalogue, default_catalogue
        path = Path(args.catalogue) if args.catalogue else default_catalogue()
        if not path.exists():
            print(f"no BlueBrixx catalogue at {path}: run `python3 -m lego_engine.shop crawl` first", file=sys.stderr)
            return 2
        catalogue = Catalogue.load(path)
    if args.cheapest:
        from .shop import cheapest_sizes
        settings, result, _order, trace = cheapest_sizes(legolizer, settings, catalogue, progress=say,
                                                         max_parts=args.max_parts)
    else:
        result = legolizer.run(settings)
    out = Path(args.out) if args.out else default_out_dir(settings)
    result.save_json(out / "result.json")
    summary = {"result": str(out / "result.json"), **{k: result.stats[k] for k in
               ("bricks", "shaped", "special", "layers", "grid", "size_mm", "counts", "groups", "floating", "stable")},
               "timings": result.timings}
    for key in ("details", "craft", "technic"):
        if key in result.stats:
            summary[key] = result.stats[key]
    if result.model.empty:
        summary["error"] = "no bricks - nothing exported (see the message above)"
        print(json.dumps(summary, indent=1))
        return 2
    if args.stl != "none":
        from .export_stl import write_stl_stack
        write_stl_stack(result, out / "stl", args.stl, hollow_bricks=args.hollow_bricks, progress=say)
        summary["stl"] = str(out / "stl")
    if args.fcstd:
        from .export_freecad import write_fcstd
        fc = write_fcstd(result, out / f"{Path(settings.input).stem}.FCStd", include_input=not args.no_input,
                         hollow=not args.solid_fc, progress=say)
        summary["fcstd"], summary["macro"] = fc["fcstd"], fc["macro"]
        summary["fit"], summary["stacking"] = fc["fit"], fc["stacking"]
        if fc.get("warnings"):
            summary["fcstd_warnings"] = fc["warnings"]
    if args.manual:
        from .export_manual import write_manual
        man = write_manual(result, out / "manual", pdf=not args.no_pdf, progress=say)
        summary["manual"] = man["pdf"] or man["tex"]
    if args.cheapest:
        summary["sizes"] = ",".join(f"{a}x{b}" for a, b in settings.sizes)
        summary["colour_sizes"] = format_colour_sizes(settings.colour_sizes)
        summary["cheapest_trials"] = len(trace)
    if args.order:
        from .export_order import write_order
        from .shop import needs, price
        order = price({Path(settings.input).stem: needs(result)}, catalogue)
        res = write_order(order, out / "order", args.order, progress=say)
        summary["order"] = res["pdf"] or res["tex"]
        summary["order_cost"] = {"parts": order.parts_cost, "shipping": order.shipping, "packs": order.packs,
                                 "missing": len(order.missing)}
    if args.png:
        from lego_gui.scene import render_png
        summary["png"] = str(render_png(result, args.png))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
