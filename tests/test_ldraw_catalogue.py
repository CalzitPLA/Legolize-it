"""The LeoCAD catalogue (lego_engine.ldraw_catalogue): reading a parts library (a small one written here), the bundled
snapshot of LeoCAD's whole library, the "leocad" range and the window's catalogue browser."""
import gzip
import json

import pytest

from lego_engine.catalogues import CATALOGUES, NOTICE, available, restrict
from lego_engine.ldraw_catalogue import DATA, build, default, ldraw_parts, load, main, save

STUD = "0 Stud\n0 Name: stud.dat\n4 16 6 0 0 0 0 6 -6 0 0 6 -4 0\n4 16 0 -4 6 0 0 6 0 -4 0 0 -4 0\n"
TUBE = "0 Stud Tube\n0 Name: stud4.dat\n4 16 8 0 0 0 0 8 0 20 8 8 20 0\n"          # 20 LDU down from its origin
BOX = "0 Box\n0 Name: box.dat\n4 16 -1 0 -1 1 0 -1 1 0 1 -1 0 1\n4 16 -1 1 -1 1 1 -1 1 1 1 -1 1 1\n"


def write_library(root):
    """A brick 2x4 the way LDraw draws it (a box subpart turned and scaled, studs and tubes as primitives), a plate
    2x2 turned by 90 degrees inside a shortcut, a moved part and an alias."""
    (root / "parts" / "s").mkdir(parents=True)
    (root / "p").mkdir()
    (root / "p" / "stud.dat").write_text(STUD)
    (root / "p" / "stud4.dat").write_text(TUBE)
    (root / "p" / "box.dat").write_text(BOX)
    studs = "".join(f"1 16 {x} 0 {z} 1 0 0 0 1 0 0 0 1 stud.dat\n" for x in (-30, -10, 10, 30) for z in (-10, 10))
    tubes = "".join(f"1 16 {x} 4 0 1 0 0 0 1 0 0 0 1 stud4.dat\n" for x in (-20, 0, 20))
    (root / "parts" / "s" / "3001s01.dat").write_text(
        "0 ~Brick  2 x  4 without Studs\n0 Name: s\\3001s01.dat\n0 !LDRAW_ORG Subpart UPDATE 2004-03\n"
        "1 16 0 24 0 40 0 0 0 -24 0 0 0 20 box.dat\n" + tubes)
    (root / "parts" / "3001.dat").write_text(
        "0 Brick  2 x  4\n0 Name: 3001.dat\n0 Author: James Jessiman\n0 !LDRAW_ORG Part UPDATE 2004-03\n"
        "0 !LICENSE Licensed under CC BY 4.0 : see CAreadme.txt\n\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\3001s01.dat\n"
        + studs)
    (root / "parts" / "3022.dat").write_text(
        "0 Plate  2 x  2\n0 Name: 3022.dat\n0 !LDRAW_ORG Part UPDATE 2004-03\n0 !KEYWORDS square, flat\n"
        "1 16 0 8 0 0 0 1 0 -8 0 -20 0 0 box.dat\n1 16 0 8 0 20 0 0 0 -8 0 0 0 20 box.dat\n"
        + "".join(f"1 16 {x} 0 {z} 1 0 0 0 1 0 0 0 1 stud.dat\n" for x in (-10, 10) for z in (-10, 10)))
    (root / "parts" / "3021.dat").write_text("0 Plate  2 x  3\n0 Name: 3021.dat\n0 !LDRAW_ORG Part\n"
                                             "1 16 0 8 0 30 0 0 0 -8 0 0 0 20 box.dat\n")
    (root / "parts" / "3023.dat").write_text("0 ~Moved to 3023b\n0 Name: 3023.dat\n0 !LDRAW_ORG Part UPDATE 2020-01\n"
                                             "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3023b.dat\n")
    (root / "parts" / "3023b.dat").write_text("0 Plate  1 x  2\n0 Name: 3023b.dat\n0 !LDRAW_ORG Part\n"
                                              "0 !CATEGORY Plate\n1 16 0 8 0 20 0 0 0 -8 0 0 0 10 box.dat\n")
    (root / "parts" / "6590.dat").write_text("0 =Plate  2 x  2\n0 Name: 6590.dat\n0 !LDRAW_ORG Part Alias\n"
                                             "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3022.dat\n")
    return root


def test_a_library_read_part_by_part(tmp_path):
    data = build(str(write_library(tmp_path / "ldraw")))
    parts = {p["id"]: p for p in data["parts"]}
    assert set(parts) == {"3001", "3022", "3021", "3023", "3023b", "6590"}      # parts/ only, not subparts
    b = parts["3001"]
    assert b["title"] == "Brick  2 x  4" and b["category"] == "Brick" and "type" not in b       # "Part": the default
    assert b["bbox"] == [-40.0, 40.0, -4.0, 24.0, -20.0, 20.0]                 # studs 4 LDU above the top
    assert (b["w"], b["d"], b["h"], b["studs"], b["tubes"]) == (4, 2, 3.0, 8, 3)
    p = parts["3022"]                                                           # turned by 90 degrees about y
    assert (p["w"], p["d"], p["h"], p["studs"]) == (2, 2, 1.0, 4) and p["keywords"] == ["square", "flat"]
    assert parts["3021"].get("studs", 0) == 0 and parts["3021"]["h"] == 1.0      # no studs: the box alone
    assert parts["3023"]["moved_to"] == "3023b" and parts["3023"]["hidden"]
    assert parts["6590"]["alias_of"] == "3022" and parts["6590"]["type"] == "Part Alias"


def test_saved_catalogue_searches_resolves_and_finds_plain_sizes(tmp_path):
    out = save(build(str(write_library(tmp_path / "ldraw"))), tmp_path / "cat.json.gz")
    assert out.read_bytes() == save(json.load(gzip.open(out, "rt")), tmp_path / "again.json.gz").read_bytes()
    cat = load(str(out))
    assert cat.resolve("3023").id == "3023b" and cat.part("3001.DAT").title == "Brick  2 x  4"
    assert [p.id for p in cat.search("plate 2 x 2")][:2] == ["3022", "6590"]   # the title as written first
    assert [p.id for p in cat.search("plate 2 x 1")] == ["3023b"]                # either order of the sides
    assert not cat.search("plate 4") and not cat.search("late")                 # words from their start
    assert [p.id for p in cat.search("flat")] == ["3022"]                       # keywords count
    assert "3023" not in [p.id for p in cat.search("")] and "3023" in [p.id for p in cat.search("", include_hidden=True)]
    assert cat.plain("brick", 4, 2) == "3001" and cat.plain("plate", 2, 2) == "3022" and cat.plain("plate", 4, 4) is None
    assert ldraw_parts("2x4", "brick", cat) == ("3001",) and ldraw_parts("2x2", "plate", cat) == ("3022",)
    assert ldraw_parts("curve_2x1", "plate", cat) is None                       # shaped pieces: Legolize it's own


def test_the_bundled_snapshot_is_leocads_whole_library():
    assert DATA.exists()
    cat = default()
    assert len(cat) > 18000 and sum(not p.hidden for p in cat.parts.values()) > 15000
    assert "CC BY 4.0" in cat.license and cat.date and "ldraw" in cat.source.lower()
    b = cat.part("3001")
    assert (b.title, b.w, b.d, b.h, b.studs, b.tubes) == ("Brick  2 x  4", 4, 2, 3.0, 8, 3)
    assert cat.resolve("4073").id == "6141"                                     # moved parts point on
    assert cat.search("technic gear 8")[0].id == "3647" and cat.search("3001")[0].id == "3001"
    assert {"Brick", "Plate", "Tile", "Slope", "Technic"} <= set(cat.categories())


def test_the_leocad_range_and_the_ldraw_numbers():
    assert CATALOGUES["leocad"].url and "LDraw" in NOTICE and "CC BY 4.0" in NOTICE
    bricks, plates = available("leocad", "brick"), available("leocad", "plate")
    assert ldraw_parts("2x4", "brick") == ("3001",) and ldraw_parts("2x4", "plate") == ("3020",)
    assert ldraw_parts("tile_4x1", "plate") == ("2431",) and ldraw_parts("bar_4", "plate") == ("87994", "4085c")
    assert ldraw_parts("round_1", "brick") == ("3062b",) and ldraw_parts("round_1", "plate") == ("6141",)
    assert {"2x4", "1x1", "tile_2x2", "flower_1", "bar_7", "gear_8"} <= plates and "1x16" in bricks
    assert "curve_2x1" not in plates and "slope_2x1" not in bricks              # shaped pieces: not in it
    sizes, off = restrict("leocad", "brick")
    assert (1, 1) in sizes and (2, 4) in sizes and "curve_2x1" in off and "tile_2x2" not in off


def test_the_command_line(capsys):
    assert main(["search", "brick", "2", "x", "4", "--limit", "2"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith("3001 ") and "2 shown" in out
    assert main(["info", "3023"]) == 0 and '"3023b"' in capsys.readouterr().out
    assert main(["info", "no-such-part"]) == 1
    assert main(["stats"]) == 0 and "Brick" in capsys.readouterr().out


def test_the_browser_window():
    pytest.importorskip("PyQt5")
    from PyQt5 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from lego_gui.leocad_dialog import SHOWN, LeoCadDialog
    from lego_gui.parts_dialog import PartsDialog
    dlg = LeoCadDialog(None, "brick 2 x 4")
    assert dlg.table.item(0, 0).text() == "3001" and dlg.table.item(0, 3).text() == "2 x 4"
    dlg.query.setText("")
    assert dlg.refresh() > 15000 and dlg.table.rowCount() == SHOWN               # the whole library, a page shown
    dlg.category.setCurrentIndex(dlg.category.findData("Technic"))
    assert all(dlg.table.item(r, 2).text() == "Technic" for r in range(dlg.table.rowCount()))
    parts = PartsDialog(None, "leocad", "brick", ())
    col = 2 + [n for n in CATALOGUES if n != "standard"].index("leocad")
    assert parts.items["2x4"].text(col) == "3001" and parts.items["curve_2x1"].isDisabled()
    assert app is not None
