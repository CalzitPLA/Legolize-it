# Legolize it - STL/STEP parts into stud-and-tube bricks

A workbench on SHaPe ReCo's layout (`../SHaPe_ReCo`): `lego_engine/` (the pipeline, like `reco_engine/`), `lego_gui/`
(PyQt5 + VTK window, like `reco_gui/`), `install.sh` (venv `~/.local/share/legolize-it/venv`, command `legolize-it`,
desktop entry), `tests/`, `packaging/logo/` (the logo, made with Blender and by the framework itself). Started
2026-11-11. The name is a pun on "Legalize it" - the logo is a Golden Teacher mushroom of bricks, not fully built.

Read `README.md` (use, pipeline, limits) and `docs/CODEMAP.md` (modules, data flow) before exploring the code.

## Commands (from the repository root)

- Tests: `python3 -m pytest tests -q` (~10 s, the whole suite; the FreeCAD tests skip without freecadcmd; the server
  tests use a stand-in for ssh - never the user's hosts).
- Window: `python3 -m lego_gui [part] [--studs N] [--unit plate] [--run]`; headless check:
  `QT_QPA_PLATFORM=offscreen python3 -m lego_gui part.stl --screenshot out.png` (Qt's offscreen platform has no VTK
  widget; the view then renders the same scene offscreen - `lego_gui/scene.py`, `render_png`).
  The window needs the user's display: start it in the background and let the user look.
- Command line: `python3 -m lego_engine part.step --studs 24 --unit plate --shapes all --special --stl layers --fcstd
  --manual --out DIR [--png P] [--server HOST]`; servers: `python3 -m lego_engine.remote list|add|check|sync`.
- Logo: `python3 packaging/logo/make_logo.py` (~1.5 min; `--quick` for a 512 px look).
- Installed: `legolize-it`, `legolize-it cli ...`, `legolize-it check`, `legolize-it shop crawl|order ...`,
  `legolize-it leocad search|info|stats|build` (the launcher gets `leocad` from install.sh: re-run it once).
- LeoCAD catalogue: `python3 -m lego_engine.ldraw_catalogue search|info|stats`; the bundled snapshot
  `lego_engine/data/leocad_catalogue.json.gz` is rebuilt with `build --out lego_engine/data/leocad_catalogue.json.gz`
  only when asked (~20 s; same bytes for the same library on the same day - the date is in it). `docs/WISSEN.html`: the minibau handbook (German, copied
  from the Acquise project; its local paths and the kit's price left out).
- Buying (BlueBrixx): a dated snapshot of the catalogue is in the repository (`lego_engine/data/
  bluebrixx_catalogue.json`, used when there is no own crawl - the user wants it so others need not load the shop's
  servers; refresh it from a new `python3 -m lego_engine.shop crawl` only when asked), then `--cheapest --order de`
  on the command line, or `python3 -m lego_engine.shop order NAME=result.json|manual.tex ... --lang de --out DIR`
  for one order over several builds.

## Facts measured here (don't re-derive)

- LeoCAD's library here (2026-12-06) is Debian's `ldraw-parts-free` 2502+dfsg: 18,297 files in parts/, every one CC
  BY 4.0, 15,077 visible (not "~"/"_", not moved), all subfiles found. It lacks parts that may not be passed on - plate
  8x8 (41539), gears 24/40 (3648, 3649), axles 5/7 (32073, 44294), several big bricks - so they are outside the
  "leocad" range. Pick a Brick design numbers (technic.py) are not always LDraw numbers: `TECHNIC_LDRAW`. Boxes: a
  subfile's 8 corners overestimate round parts turned by 45 degrees (60474 came out 4.35 studs wide); extreme points
  along 26 directions give 4 x 4 exactly.

- Fill fraction by winding number (libigl `fast_winding_number`, 200k points in 35 ms), sub-sampled per cell. Bodies
  must be oriented outward (a body with inward normals counts -1 and vanishes); overlapping bodies are fine (union).
- Thin walls (sheet metal, the 6.35 m IPE portal frame in `examples/`) fill no cell to the threshold and fall between
  the sample points (0.3 mm flanges at 24 studs): `thin_walls` / `--thin-walls` takes every cell the surface passes.
  An empty result says so in the log.
- Running bond (2026-11-11): without the seam term in `layout.py` every layer of the frame's beam started with an
  8-long brick, the joints lined up and the beam's middle floated (5 bricks at 24 studs, 12 at 32). With it: one group,
  0 floating; 0.4-3.3 % more bricks over the frame, the sphere and the mushroom at several sizes. Only the end along a brick's length counts (a crossing brick's
  side always lies on joints below; counting it filled crossing layers with 1x1s).
- ABC dataset (the user's local copy of chunk 0000 - 500 STEP parts with a `manifest.csv` - next to the thesis
  material, not in this repository; ask for its folder;
  check: `python3 scripts/check_parts.py <dir> --sample 40 --seed 11 --stl`). 2026-11-11: 20 parts with both exports
  and 40 random with the slabs - all fine. What the first pass found and fixed: sheet metal, profiles and slim bars gave
  no bricks (thin walls now "auto" by default: 25 of 40 parts use it; solid parts are unchanged - tested); the frame
  joints of an assembly and a fin on a block did not hold (repair passes, `layout_connected`); a small stray body in
  the lowest layer made the whole model "floating" (the largest group is never floating); sizing by the longest
  horizontal side made a 25 x 25 x 1219 mm rod 642 layers tall (now the longest side in any direction - the logo is
  pinned to `--scale 2.2568`, its bricks are unchanged); unbounded STEP surfaces broke the FreeCAD input (now an exact
  similarity transform, else the tessellated mesh, else left out with a warning); an empty model crashed the CLI's
  exports (now exit code 2 with a message).
- FreeCAD: in FreeCAD 1.x a group's `Shape` is the compound of its children (don't count solids over groups). The
  colour macro next to the `.FCStd` stays as a fallback (FreeCAD 0.2x, or to set the colours again).
- FreeCAD colours (2026-11-12): `FreeCADGui.setupWithoutGUI()` in freecadcmd still gives no ViewObjects. The export
  writes GuiDocument.xml + one `ShapeAppearance` file per object (PropertyMaterialList version 3: uint32 count; per
  material ambient, diffuse, specular, emissive as packed 0xRRGGBBAA uint32 LE, float32 shininess, float32
  transparency; then 3 empty strings (uint32 0) per material) - byte-identical to freecadcmd's own record (a test).
  Zip order matters: FreeCAD reads files in the order they were announced, so GuiDocument.xml and its records go after
  FreeCAD's entries. That the FreeCAD window shows them is the user's check (the rule below).
- Stud fit (2026-11-12): wall 1.2 / tube 6.51 left 0.3 at the walls and 0 at the tubes; now all from one play
  (`socket_clearance`, 0.15): wall 1.35, tube 6.2137, post 2.9, socket 5.1. A round corner's outer cell is partly
  material without a seat: the stud below ran into it (6.8 mm3) until every cell over a stud got a socket.
  `stacking_check` (manifold3d) and the FreeCAD export's check (OpenCASCADE, 60 pairs): overlap 0, gap 0.15.
- Makers' ranges (2026-11-25, asked: "keep copyright in mind and refer to their website"): `catalogues.py` holds
  facts only - sizes, part types, part numbers; never the makers' names of parts, pictures, prices or descriptions;
  link their websites for those, and keep the trademark notice (`catalogues.NOTICE`) wherever the program shows or
  writes the names (the user asked, 2026-11-25: "add the trademarks to the software"; the name Legolize it stays):
  README, About (F1), parts dialog, help texts, installer, manual title page, order lists, STL README.txt, FreeCAD
  comment. Symbols (asked 2026-11-25, "a trademark tag for juristical safety"): LEGO® (registered for certain),
  Technic™ and BlueBrixx™ (™ is always allowed; ® on a mark not known to be registered can be misleading);
  TRADEMARKS.md says it at length; the README links it at the top. The CLI's `--catalogue` is the shop's price file (BlueBrixx), so the
  range is `--range`.
- Artsy mode (2026-11-24, asked: "use the lego rods and the more special parts were cross shaped rods fit in ... the
  focus shouldnt be anymore on the exact iou more on the craftmanship"): see README. Measured on the way: a stack
  filled two 9.6 mm bricks into every 16.5 mm stripe and ran 5 cm past its coil into the next wheel (now the closest
  length mix, and no part beyond the body); trimesh's edge split and `merge_vertices()` (no merge_norm) left an
  unwelded input as 22 000 single triangles - components are found by shared vertex positions (`artsy.components`);
  a post that met its own group's brick counted as holding; a tile on a post's top hid the support brick's stud
  (details treat assembly cells as covering); a stud-less shaped piece under a support (contact cells stay plain).
  In plate layers artsy lays no shaped pieces (plate-height curves and round corners are mostly not real parts).
  Pick a Brick sells axles in black (even lengths) and grey (odd), rims 18x14 only black and grey, round bricks 2x2
  with axle hole in ten colours.
- Details (2026-11-24, `details.py`, asked for "rods and bars ... a more lego like look"): tiles, rods and bars are
  piece types in `shapes.CATALOGUE` (forms "tile": a box without studs; "bar": two 1x1 clip plates and a 3.18 mm bar
  between, outline op "bar" in geometry and freecad_build) but are laid by rule, not by `fit_pieces` - they are not in
  FAMILIES. A bar is one piece over its run with a stud and a seat at each end only, so `connectivity` needs no change.
  Bars need a free run whose ends hold on something below or above: a run that touches only sideways (the beam pipe
  through end-caps) gets none. Thin input faces on a cell boundary make the thin-wall rule fill the layer above too -
  the demo rod got no bar until it lay inside one layer. No tile is larger than 2x6 here, so a 2x8 or 4x4 top stays a
  studded plate. With the window's defaults (shapes on) the surface fit claims round columns before the rods rule.
- Flowers (2026-11-25, asked for parts like LEGO's botanical sets, "add Botanicals parts to engine"): details
  "flowers" - forms "petals" (five) and "leaves" (three) in `shapes` (1x1 plates whose plan is `bloom(form, angle)`,
  extrude_z; a stud and a seat like a round 1x1), keys flower_1 / leaves_1 (LEGO 24866 / 32607,
  `catalogues.BOTANICAL_DESIGNS`; LEGO range only). Pick a Brick, read 2026-11-25: 24866 "FLOWER 1X1" in 25 colours,
  32607 "PLANT, W/ PLATE 1X1"; the four-petal 33291 is not sold there (it was the first choice - check the shop). By colour, so `apply(..., colours=)` gets each brick's palette name
  from the pipeline (`_source_colours` snapped); greens are leaves, `details.NOT_BLOSSOM` (greys, browns, tans, black)
  neither. Never on by default: "all" and the modes mean `SET_DETAILS` (a red roof is no blossom); with artsy,
  `--details flowers` adds to the artsy details. A blossom plate on a stem is not split (its 1x1s would fall) - the
  connectivity check as for the tiles. The 1x1 parts give texture, not the large leaf and petal shapes of the sets.
- Shaped pieces (2026-11-12): without the per-cell rule (no cell more than 0.05 worse than its brick) inverted slopes
  stuck out of a sphere's equator like blades; pieces holding only each other floated (stacked round corners) - they
  are dropped after the layout. min_gain 0.2 (0.12 filled half-filled cells of flat faces with 1x1 round corners).
  Deviation, bricks -> shaped: sphere 12.9 -> 8.8 % (12 studs), 6.3 -> 4.4 % (24); the mushroom 26 -> 19 % (24); specials add little at tolerance 0.3. Thin-wall cells may be special at >= 10 % material
  (a cone's tip), sheet metal (4 %) stays bricks.
- Pieces must belong to a group with bricks (2026-11-12): special pieces along a cylinder's round bottom edge had too
  little material at their faces for a stud and stood alone on the ground - "9 groups, 0 floating" on the capsule
  example; now dropped like floating pieces. Example inputs whose depth is not whole studs put flat faces mid-cell
  (a sign 2.07 studs deep: 35 % deviation, 1.4 % at exactly 2) - make such inputs whole studs deep.
- README pictures (docs/images/) and the example manuals (examples/manuals/) are made from the repository's own
  examples (the mushroom, examples/capsule.step) - the commands are in the README.
- Manual pictures render in the GUI thread (VTK offscreen next to the QVTK widget works on X11, checked on the user's
  display); LaTeX runs in the worker. Exports clicked during a live update used to be dropped silently ("no manual
  gets exported", 2026-11-12); they queue now, and STL/FreeCAD exports write the manual too.
- Servers: only ssh aliases are read (never HostName/User); servers.json lives in ~/.config/legolize-it. A stand-in
  ssh that sets HOME hides ~/.local packages (the test sets only TMPDIR).
- Never launch the FreeCAD GUI or an AppImage yourself (the user's rule, also in SHaPe ReCo); "Open in FreeCAD" in the
  window is the user's own action.
- Debian's Blender 4.3 runs the system Python 3.13 (numpy available), has no OpenImageDenoise and no OptiX: the logo
  renders on the CPU with adaptive sampling (384 samples, ~80 s at 1024 px). trimesh rejects binary PLY with mixed
  quads and triangles: the Blender model exports triangles only. AgX pales the plastic colours: the logo uses
  "Standard" with exposure -0.9.

- BlueBrixx part packs (2026-11-24): one part in one colour per pack; the colour is only on the product page, as
  `itemprop="mpn"` content `BPP<design>-<colour>` with BrickLink-like names (light_bluish_gray, medium_dark_flesh) and
  the attribute split over two lines; the "Available exclusively online" note comes after an SVG icon of ~560 chars
  (a 400-char window missed every one). All in-stock brick and plate packs carried it - not sold in the stores.
  Everything needed is in the first ~225 kB of a page (240 kB are read). robots.txt allows /en/partpacks/ and /en/prod/.
- Cheapest sizes (2026-11-24): a global catalogue is not enough - a size used in six colours is six packs (the
  palette brush, 6 colours: 272.80 EUR / 24 packs with the cheapest global catalogue, 144.85 EUR with sizes per
  colour; kinderwagen 135.30 -> 124.30, excavator 111.45 -> 91.45 at --studs 21). Hence `LegoSettings.colour_sizes`
  (the layout uses a size in a colour only where allowed; a hidden brick takes a colour that has its size). The search
  starts each colour with the sizes the shop sells in it (no missing parts), then drops sizes per colour. A
  single-size greedy stalls: on a wall, dropping 1x8 made the layout use 1x3 (not sold), so neither drop paid alone -
  the "keep only the used sizes" move fixes it (tests/test_shop.py). 1x1 always stays (it fills any cell): where the
  shop has no 1x1 in a colour (silver, yellow, light nougat bricks), the order buys the nearest colour it has
  ("statt ..."). Fewer sizes mean more bricks: --max-parts caps it (the coaster: ~300 asked, 327 at 330).
- Two colours for five builds bought together (`shop plan`, 2026-11-24; coaster, palette brush, excavator,
  kinderwagen, squirrel): light + dark bluish grey 164.60 EUR / 28 packs / 62 % of the pieces used; light grey +
  black 185.55; white + dark grey 192.75; tan + dark tan 202.65; white + black 214.70 (the greys come in all 11
  sizes as bricks and plates, cheapest per piece). Below 100 EUR was not reached at the same resolution. A colour
  missing from a build's roles slipped through as a third colour (the squirrel's tail tip snapped to medium nougat:
  three packs, one of them for a single brick) - plan now gives every palette colour a role (else by lightness).
- Hidden inner cells take the nearest surface's colour: a model whose inner layer lies under a coloured pattern
  needs those cells kept in the main colour, or it buys packs of colours nobody sees.

## Working style

- Results are visual: end by showing them (the window, or `--png` / `render_png`), and look at renders before claiming
  they are right.
- Results and exports go to `~/legolize_results/<part>/` unless asked otherwise.
- Repository: github.com/CalzitPLA/Legolize-it (public; commits as CalzitPLA with the GitHub noreply address, set in
  this repository's config). Commit and push when asked; keep personal paths out of published files (Blender
  files are saved with `bpy.data.libraries.write`, not the main-file save, which stores the file browser's folder).
