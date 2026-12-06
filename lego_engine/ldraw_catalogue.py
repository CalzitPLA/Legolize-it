"""The LeoCAD catalogue: every part in the parts library LeoCAD shows (the LDraw Parts Library), with its title,
category, keywords and measurements - the whole catalogue, searchable, and the source of the "leocad" range
(lego_engine.catalogues).

    load(path=None) -> LeoCadCatalogue      an own build (~/.cache/legolize-it/leocad_catalogue.json.gz), else the
                                            bundled snapshot (lego_engine/data/leocad_catalogue.json.gz)
    cat.part("3001") -> Part                cat.search("brick 2 x 4", category="Brick", limit=20) -> [Part]
    cat.plain("brick", 2, 4) -> "3001"      the plain part of a size (brick, plate, tile), None if the library has none
    ldraw_parts("2x4", "brick") -> ("3001",)  a Legolize it part in LeoCAD's library (None: not there)
    build(library=None) -> dict             read a library folder (LeoCAD's: see library_dir)

    python3 -m lego_engine.ldraw_catalogue build [--library DIR] [--out FILE]
    python3 -m lego_engine.ldraw_catalogue search TEXT [--category C] [--all] [--limit N]
    python3 -m lego_engine.ldraw_catalogue info ID
    python3 -m lego_engine.ldraw_catalogue stats

A Part: id (file name without .dat), title, category (the !CATEGORY meta, else the title's first word - the LDraw
rule LeoCAD follows), keywords, type (Part, Part Alias, Shortcut ...), moved_to / alias_of, hidden (titles starting
with "~" or "_", moved parts: LeoCAD's part list leaves them out), license, and measurements from the geometry: the
bounding box in LDraw units (y down, 20 LDU = one stud, 8 LDU = one plate), the footprint in studs (w x d), the height
in plates, the studs on top and the tubes underneath (stud*.dat / stud4*.dat primitives, counted through subfiles).
Each file keeps its extreme points along 26 directions; boxes are exact for turns by right angles and by 45 degrees.

The titles, numbers and measurements come from the LDraw Parts Library (library.ldraw.org), CC BY 4.0 - see the
library's CAreadme.txt; the snapshot records the library and the date it was read.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import gzip
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np

DATA = Path(__file__).with_name("data") / "leocad_catalogue.json.gz"
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "legolize-it" / "leocad_catalogue.json.gz"
TOP_STUD = re.compile(r"^stud(2a?|6a?|10|15|17a|22a|23|28|29)?\.dat$")
TUBE = re.compile(r"^stud4\w*\.dat$")
SUBDIRS = ("parts", "p", "parts/s", "p/48", "p/8")
LICENSE_DEFAULT = "Licensed under CC BY 4.0 : see CAreadme.txt"      # every part of the 2025-02 library says this
# the 26 directions of a 3x3x3 cube: a shape keeps its extreme points along them, so a box stays exact under turns by
# right angles and by 45 degrees about the axes (round parts are made of primitives turned that way)
_DIRS = np.array([(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1) if (a, b, c) != (0, 0, 0)], float)


@dataclass
class Part:
    id: str
    title: str
    category: str
    type: str = "Part"
    keywords: List[str] = field(default_factory=list)
    license: str = ""
    moved_to: Optional[str] = None
    alias_of: Optional[str] = None
    hidden: bool = False
    bbox: Optional[List[float]] = None        # x0, x1, y0, y1, z0, z1 in LDU
    w: int = 0                                 # footprint in studs along x
    d: int = 0                                 # along z
    h: float = 0.0                             # height in plates (8 LDU), studs on top not counted
    studs: int = 0                             # studs on the top face
    tubes: int = 0                             # stud4 tubes underneath
    incomplete: bool = False                   # a subfile was missing from the library

    def label(self) -> str:
        return f"{self.id}  {self.title}"


# ------------------------------------------------------------------------------------------------ library location
def library_dir(explicit: Optional[str] = None) -> Path:
    """LeoCAD's parts library folder: explicit, LDRAWDIR, LeoCAD.conf's PartsLibrary (a folder), then the usual
    places (/usr/share/ldraw: Debian's ldraw-parts, ~/ldraw)."""
    cands: List[Path] = []
    if explicit:
        cands.append(Path(explicit))
    if os.environ.get("LDRAWDIR"):
        cands.append(Path(os.environ["LDRAWDIR"]))
    conf = Path.home() / ".config" / "LeoCAD Software" / "LeoCAD.conf"
    if conf.exists():
        for line in conf.read_text(errors="replace").splitlines():
            if line.startswith("PartsLibrary="):
                cands.append(Path(line.split("=", 1)[1].strip()))
    cands += [Path("/usr/share/ldraw"), Path("/usr/local/share/ldraw"), Path.home() / "ldraw", Path("/usr/share/leocad/ldraw")]
    for c in cands:
        if (c / "parts").is_dir():
            return c
    raise FileNotFoundError("no LDraw parts library found (LeoCAD's): give --library DIR or set LDRAWDIR")


def _version(pkg: str) -> str:
    try:
        r = subprocess.run(["dpkg-query", "-W", "-f=${Version}", pkg], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


# ------------------------------------------------------------------------------------------------ reading
class _Reader:
    def __init__(self, lib: Path):
        self.lib = lib
        self.index: Dict[str, Path] = {}
        for sub in reversed(SUBDIRS):           # earlier folders win (parts before p)
            d = lib / sub
            if d.is_dir():
                prefix = "s/" if sub.endswith("/s") else ("48/" if sub.endswith("/48") else ("8/" if sub.endswith("/8") else ""))
                for f in d.iterdir():
                    if f.suffix.lower() == ".dat":
                        self.index[(prefix + f.name).lower()] = f
                        if not prefix:
                            self.index.setdefault(f.name.lower(), f)

    def find(self, name: str) -> Optional[Path]:
        n = name.strip().replace("\\", "/").lower()
        return self.index.get(n) or self.index.get(os.path.basename(n))

    @lru_cache(maxsize=None)
    def geom(self, name: str):
        """-> (reps: up to 26 extreme points of the shape or None, studs [(x,y,z)], tubes count, incomplete)"""
        path = self.find(name)
        if path is None:
            return None, [], 0, True
        pts: List[np.ndarray] = []
        own: List[float] = []
        studs: List[Tuple[float, float, float]] = []
        tubes = 0; incomplete = False
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            t = line.split()
            if not t:
                continue
            if t[0] == "1" and len(t) >= 15:
                try:
                    x, y, z = map(float, t[2:5]); m = np.array(list(map(float, t[5:14]))).reshape(3, 3)
                except ValueError:
                    continue
                sub = " ".join(t[14:]).replace("\\", "/").lower()
                base = os.path.basename(sub)
                if TOP_STUD.match(base):
                    studs.append((x, y, z))
                elif TUBE.match(base):
                    tubes += 1
                reps, sst, stu, sinc = self.geom(sub)
                incomplete |= sinc
                tubes += stu
                off = np.array([x, y, z])
                if reps is not None:
                    pts.append(reps @ m.T + off)
                if sst:
                    for v in (np.array(sst) @ m.T + off):
                        studs.append((float(v[0]), float(v[1]), float(v[2])))
            elif t[0] in ("2", "3", "4", "5"):
                n = {"2": 2, "3": 3, "4": 4, "5": 2}[t[0]]
                try:
                    own += list(map(float, t[2:2 + 3 * n]))
                except ValueError:
                    continue
        if own:
            pts.append(np.array(own).reshape(-1, 3))
        if not pts:
            return None, studs, tubes, incomplete
        allp = np.concatenate(pts)
        reps = allp[np.unique(np.argmax(allp @ _DIRS.T, axis=0))]
        return reps, studs, tubes, incomplete


def _header(path: Path) -> Dict[str, object]:
    h: Dict[str, object] = {"title": "", "type": "", "category": "", "keywords": [], "license": "", "refs": []}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s:
            continue
        if not h["title"]:                                  # the first line is the title
            h["title"] = s[1:].strip() if s.startswith("0") else s
            continue
        if s.startswith("0 !LDRAW_ORG"):
            h["type"] = re.sub(r"\s+(UPDATE|ORIGINAL)\b.*$", "", " ".join(s.split()[2:])).strip()
        elif s.startswith("0 !CATEGORY"):
            h["category"] = s[len("0 !CATEGORY"):].strip()
        elif s.startswith("0 !KEYWORDS"):
            h["keywords"] += [k.strip() for k in s[len("0 !KEYWORDS"):].split(",") if k.strip()]
        elif s.startswith("0 !LICENSE"):
            h["license"] = s[len("0 !LICENSE"):].strip()
        elif s.startswith("1 "):
            t = s.split()
            if len(t) >= 15:
                h["refs"].append(" ".join(t[14:]))
    return h


_TOKEN = re.compile(r"[a-z0-9.]+")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _strip_dat(name: str) -> str:
    return name[:-4] if name.lower().endswith(".dat") else name


def _category(title: str, meta: str) -> str:
    if meta:
        return meta
    t = title.lstrip("~=_|").strip()
    return t.split()[0] if t else ""


def build(library: Optional[str] = None, progress: bool = False) -> Dict[str, object]:
    lib = library_dir(library)
    rd = _Reader(lib)
    parts: List[Dict[str, object]] = []
    files = sorted(f for f in (lib / "parts").iterdir() if f.suffix.lower() == ".dat")
    for k, f in enumerate(files):
        if progress and k % 2000 == 0:
            print(f"{k}/{len(files)}", file=sys.stderr)
        hd = _header(f)
        title = str(hd["title"])
        p = Part(id=f.stem, title=title, category=_category(title, str(hd["category"])), type=str(hd["type"]) or "Part",
                 keywords=list(hd["keywords"]), license=str(hd["license"]))
        mv = re.match(r"~Moved to\s+(\S+)", title)
        if mv:
            p.moved_to = _strip_dat(mv.group(1))
        if title.startswith("=") or "Alias" in p.type:
            refs = hd["refs"]
            if len(refs) == 1:
                p.alias_of = _strip_dat(os.path.basename(refs[0].replace("\\", "/")))
        p.hidden = title.startswith(("~", "_")) or p.moved_to is not None
        reps, studs, tubes, inc = rd.geom(f.name.lower())
        p.incomplete = inc
        if reps is not None:
            lo, hi = reps.min(0), reps.max(0)
            p.bbox = [round(float(v), 2) for v in (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2])]
            p.w = int(round(float(hi[0] - lo[0]) / 20)); p.d = int(round(float(hi[2] - lo[2]) / 20))
            top = min((s[1] for s in studs), default=None)
            body_top = 0.0 if (studs and float(lo[1]) < -0.5) else float(lo[1])
            p.h = round(float(hi[1] - body_top) / 8, 2)
            p.studs = sum(1 for s in studs if top is not None and abs(s[1] - top) < 0.5)
            p.tubes = tubes
        row = {k2: v for k2, v in asdict(p).items() if v not in (None, [], "", False, 0, 0.0) or k2 in ("id", "title")}
        if row.get("type") == "Part":                       # the defaults stay out of the file
            del row["type"]
        if row.get("license") == LICENSE_DEFAULT:
            del row["license"]
        parts.append(row)
    today = _dt.date.today().isoformat()
    src = f"LDraw Parts Library at {lib}"
    for pkg in ("ldraw-parts", "ldraw-parts-free"):
        v = _version(pkg)
        if v:
            src += f" (Debian package {pkg} {v})"
    lv = _version("leocad")
    return {"date": today, "source": src, "leocad": (f"LeoCAD {lv}" if lv else ""),
            "license": "Titles, numbers and measurements derived from the LDraw Parts Library (library.ldraw.org), "
                       "CC BY 4.0 - see CAreadme.txt in the library.",
            "about": "Every part in LeoCAD's parts library (" + str(len(parts)) + " files in parts/), read by "
                     "lego_engine.ldraw_catalogue on " + today + ". Units: LDU (20 = 1 stud, 8 = 1 plate).",
            "parts": parts}


def save(data: Dict[str, object], out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    with open(out, "wb") as fh, gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0) as g:   # same bytes
        g.write(raw)                                                                                 # for same data
    return out


# ------------------------------------------------------------------------------------------------ using it
class LeoCadCatalogue:
    def __init__(self, data: Dict[str, object], path: Optional[Path] = None):
        self.date = data.get("date", ""); self.source = data.get("source", ""); self.leocad = data.get("leocad", "")
        self.license = data.get("license", ""); self.path = path
        self._hay: Dict[str, Tuple[str, Tuple[str, ...]]] = {}
        fields = set(Part.__dataclass_fields__)
        self.parts: Dict[str, Part] = {}
        for d in data["parts"]:
            p = Part(**{k: v for k, v in d.items() if k in fields})
            p.license = p.license or LICENSE_DEFAULT
            self.parts[p.id.lower()] = p

    def _words(self, p: Part) -> Tuple[str, Tuple[str, ...]]:
        got = self._hay.get(p.id)
        if got is None:
            title = _norm(p.title)
            got = self._hay[p.id] = (title, tuple(_TOKEN.findall(" ".join([p.id.lower(), title, p.category.lower()]
                                                                         + [k.lower() for k in p.keywords]))))
        return got

    def __len__(self) -> int:
        return len(self.parts)

    def part(self, pid: str) -> Optional[Part]:
        return self.parts.get(_strip_dat(str(pid)).lower())

    def resolve(self, pid: str) -> Optional[Part]:
        """follows ~Moved to (a few hops)"""
        p = self.part(pid)
        for _ in range(5):
            if p is None or not p.moved_to:
                return p
            p = self.part(p.moved_to)
        return p

    def categories(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for p in self.parts.values():
            if not p.hidden:
                out[p.category] = out.get(p.category, 0) + 1
        return dict(sorted(out.items()))

    def search(self, text: str = "", category: Optional[str] = None, include_hidden: bool = False,
               limit: Optional[int] = 50) -> List[Part]:
        """Parts with every word at the start of a word of their id, title, category or keywords ("plate 2 x 1" finds
        "Plate 1 x 2" too); the id itself first, then titles starting with the words as written, then titles holding
        them as written (whole words: "gear" is not "Gearbox"), then titles holding every word, then the rest -
        shorter titles first."""
        q = _norm(text)
        words = _TOKEN.findall(q)
        phrase = re.compile(r"(?<![a-z0-9.])" + re.escape(q) + r"(?![a-z0-9.])") if q else None
        hits = []
        for p in self.parts.values():
            if p.hidden and not include_hidden:
                continue
            if category and p.category.lower() != category.lower():
                continue
            title, tokens = self._words(p)
            if all(any(t.startswith(w) for t in tokens) for w in words):      # every word starts a word of the part
                m = phrase.search(title) if phrase else None
                rank = (0 if p.id.lower() == q else 1 if m and m.start() == 0 else 2 if m
                        else 3 if all(any(t.startswith(w) for t in _TOKEN.findall(title)) for w in words) else 4)
                hits.append((rank, len(title), p.id, p))
        hits.sort(key=lambda h: h[:3])
        out = [h[3] for h in hits]
        return out[:limit] if limit else out

    _PLAIN = {"brick": r"Brick\s+{a}\s+x\s+{b}", "plate": r"Plate\s+{a}\s+x\s+{b}",
              "tile": r"Tile\s+{a}\s+x\s+{b}(\s+with Groove)?"}

    @lru_cache(maxsize=None)
    def plain(self, kind: str, a: int, b: int) -> Optional[str]:
        """The plain part of a size: 'Brick  2 x  4' (either order of the sides), visible, not an alias."""
        pats = [re.compile("^" + self._PLAIN[kind].format(a=x, b=y) + "$") for x, y in ((a, b), (b, a))]
        best = None
        for p in self.parts.values():
            if p.hidden or p.alias_of or p.type.startswith(("Shortcut", "Subpart", "Primitive")):
                continue
            if any(r.match(p.title.strip()) for r in pats):
                if best is None or (len(p.id), p.id) < (len(best.id), best.id):
                    best = p
        return best.id if best else None


# ------------------------------------------------------------------------------------------------ Legolize it's parts
# the pieces LeoCAD's library has under a fixed number (a bar piece: the bar and its clip plate, two of those)
FIXED = {"round_1": {"plate": ("6141",), "brick": ("3062b",)}, "flower_1": ("24866",), "leaves_1": ("32607",),
         "bar_4": ("87994", "4085c"), "bar_5": ("30374", "4085c"), "bar_7": ("63965a", "4085c")}
# Technic parts whose Pick a Brick design (lego_engine.technic) is not an LDraw number in the library: the LDraw part
# of the same piece (gear 8: 10928 is the later mould of 3647; the half bush 42136 is LDraw's 32123b; the bush with
# two flanges is 3713). Tried after the designs.
TECHNIC_LDRAW = {"gear_8": ("3647",), "half_bush": ("32123b",), "bush": ("3713",)}


def ldraw_parts(pid: str, unit: str = "plate", cat: Optional[LeoCadCatalogue] = None) -> Optional[Tuple[str, ...]]:
    """The LDraw part(s) a Legolize it part is in LeoCAD's library, None if the library has none: a brick or plate
    size and a tile by its plain part (cat.plain), the round 1x1, flower, leaf and bar pieces by number (FIXED), a
    Technic part by its design numbers (lego_engine.technic; the first the library has). Shaped pieces (slopes,
    curves, round corners, domes) are Legolize it's own shapes and have no LDraw part."""
    cat = cat or default()
    m = re.fullmatch(r"(\d+)x(\d+)", pid)
    if m:
        got = cat.plain("plate" if unit == "plate" else "brick", int(m.group(1)), int(m.group(2)))
        return (got,) if got else None
    m = re.fullmatch(r"tile_(\d+)x(\d+)", pid)
    if m:
        got = cat.plain("tile", int(m.group(2)), int(m.group(1)))
        return (got,) if got else None
    fixed = FIXED.get(pid)
    if isinstance(fixed, dict):
        fixed = fixed["plate" if unit == "plate" else "brick"]
    if fixed is None:
        from .technic import PARTS
        if pid not in PARTS:
            return None
        for d in PARTS[pid].designs + TECHNIC_LDRAW.get(pid, ()):
            q = cat.resolve(d)
            if q is not None and not q.hidden:
                return (q.id,)
        return None
    found = [cat.resolve(n) for n in fixed]
    if any(q is None or q.hidden for q in found):
        return None
    return tuple(q.id for q in found)


def load(path: Optional[str] = None) -> LeoCadCatalogue:
    cands = [Path(path)] if path else [CACHE, DATA]
    for c in cands:
        if c.exists():
            with gzip.open(c, "rt", encoding="utf-8") as f:
                return LeoCadCatalogue(json.load(f), c)
    raise FileNotFoundError("no LeoCAD catalogue: run `python3 -m lego_engine.ldraw_catalogue build`")


@lru_cache(maxsize=1)
def default() -> LeoCadCatalogue:
    return load()


# ------------------------------------------------------------------------------------------------ command line
def main(argv: Optional[Iterable[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m lego_engine.ldraw_catalogue", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="read LeoCAD's parts library into a catalogue file")
    b.add_argument("--library"); b.add_argument("--out", default=str(CACHE))
    s = sub.add_parser("search", help="find parts by words in id, title, category or keywords")
    s.add_argument("text", nargs="*"); s.add_argument("--category"); s.add_argument("--all", action="store_true",
                                                                                     help="also hidden and moved parts")
    s.add_argument("--limit", type=int, default=40); s.add_argument("--catalogue")
    i = sub.add_parser("info", help="one part"); i.add_argument("id"); i.add_argument("--catalogue")
    st = sub.add_parser("stats", help="size, source and categories"); st.add_argument("--catalogue")
    a = ap.parse_args(list(argv) if argv is not None else None)
    if a.cmd == "build":
        data = build(a.library, progress=True)
        out = save(data, Path(a.out))
        print(f"{len(data['parts'])} parts from {data['source']} -> {out}")
        return 0
    cat = load(a.catalogue)
    if a.cmd == "search":
        hits = cat.search(" ".join(a.text), a.category, a.all, a.limit)
        for p in hits:
            size = f"{p.w}x{p.d}x{p.h:g}" if p.bbox else "-"
            print(f"{p.id:<16} {p.title[:60]:<60} {p.category:<14} {size}")
        print(f"{len(hits)} shown ({cat.source}, {cat.date})")
        return 0 if hits else 1
    if a.cmd == "info":
        p = cat.resolve(a.id)
        if p is None:
            print(f"{a.id}: not in the catalogue"); return 1
        print(json.dumps(asdict(p), ensure_ascii=False, indent=1))
        return 0
    print(f"{len(cat)} parts, {sum(1 for p in cat.parts.values() if not p.hidden)} shown in LeoCAD's list")
    print(f"source: {cat.source}; read {cat.date}; {cat.leocad}")
    print(f"license: {cat.license}")
    for c, n in cat.categories().items():
        print(f"  {c:<24} {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
