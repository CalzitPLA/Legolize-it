"""Flowers (lego_engine.details "flowers"): 1x1 flower plates (five petals) on blossoms, 1x1 leaf plates on leaves."""
import shutil

import numpy as np
import pytest
import trimesh

from lego_engine import LegoSettings, Legolizer
from lego_engine.analysis import connectivity
from lego_engine.catalogues import BOTANICAL_DESIGNS, available, restrict
from lego_engine.details import DETAILS, SET_DETAILS, apply, parse_details
from lego_engine.geometry import manifold_mesh, piece_print_solid, piece_solid, stacking_check
from lego_engine.layout import check_cover, layout_connected
from lego_engine.shapes import BOTANICAL, TYPES, cell_props, outline
from lego_engine.system import DEFAULT_SIZES, BrickSystem

from conftest import box


def test_all_means_the_set_like_details_flowers_only_when_named():
    assert parse_details("all") == SET_DETAILS
    assert parse_details("all, flowers") == DETAILS
    assert parse_details("flowers") == ("flowers",)


@pytest.mark.parametrize("key", BOTANICAL)
def test_flower_and_leaf_plates_are_round_1x1_plates_in_plan(key):
    """One closed solid inside its 1x1 footprint, a stud on top and a seat below (it holds like a round 1x1 plate),
    its plan a flower: not a disc - petals or leaves reach the cell's edge, the notches between them do not."""
    t = TYPES[key]
    assert t.rotations == (0,) and (t.L, t.W) == (1, 1)
    v, f = manifold_mesh(piece_solid(key, 0, 8.0, 3.2, 0.1))
    m = trimesh.Trimesh(v, f)
    assert m.is_watertight and m.volume > 0
    lo, hi = m.bounds
    assert (lo[:2] >= 0.1 - 1e-6).all() and (hi[:2] <= 7.9 + 1e-6).all()
    studs, seats = cell_props(key, 0)
    assert studs.all() and seats.all()
    r = np.hypot(*(np.asarray(outline(key, 8.0, 3.2, 0.1)["poly"]) - 4.0).T)
    assert r.max() == pytest.approx(3.9, abs=0.01) and r.min() < 0.8 * r.max()
    assert piece_print_solid(key, 3.2, BrickSystem()).volume() > 0
    pairs = stacking_check(BrickSystem(), 3.2, [key])
    assert any(p["pair"] == f"{t.label} on 2x2" for p in pairs)
    assert all(p["overlap_mm3"] == 0 for p in pairs)


def test_catalogue_lego_has_them_bluebrixx_not():
    assert set(BOTANICAL) <= available("lego", "plate")
    assert set(BOTANICAL) <= set(restrict("bluebrixx", "plate")[1])
    assert BOTANICAL_DESIGNS == {"flower_1": "24866", "leaves_1": "32607"}


def _two_layers():
    """A 2x2 block two plates high (one 2x2 plate a layer), its top a blossom; and a 1x1 column, its top a leaf."""
    occ = np.zeros((2, 2, 2), bool)
    occ[:] = True
    block = layout_connected(occ, DEFAULT_SIZES)
    col = np.ones((1, 1, 2), bool)
    stem = layout_connected(col, DEFAULT_SIZES)
    return occ, block, ["reddish_brown" if b.layer == 0 else "red" for b in block.bricks], stem


def test_blossom_tops_become_flower_plates_leaf_tops_leaf_plates():
    occ, model, names, stem = _two_layers()
    assert [(b.w, b.d) for b in model.bricks] == [(2, 2), (2, 2)]
    new, counts = apply(model, ("flowers",), "plate", colours=names)
    assert counts["flowers"] == 4
    assert sorted((b.i, b.j, b.kind) for b in new.bricks if b.layer == 1) == [
        (i, j, "flower_1") for i in range(2) for j in range(2)]
    assert [b.kind for b in new.bricks if b.layer == 0] == [""]               # covered: a plain plate
    assert not check_cover(new, occ)
    c = connectivity(new)
    assert c["groups"] == 1 and not c["floating"]
    new, counts = apply(stem, ("flowers",), "plate", colours=["green", "green"])
    assert counts["leaves"] == 1 and [b.kind for b in sorted(new.bricks, key=lambda b: b.layer)] == ["", "leaves_1"]
    new, counts = apply(stem, ("flowers",), "plate", colours=["reddish_brown"] * 2)        # a pot: nothing
    assert counts["flowers"] == counts["leaves"] == 0


def test_no_flowers_without_colours_in_brick_layers_or_switched_off():
    _occ, model, names, _stem = _two_layers()
    for kwargs in (dict(colours=None), dict(colours=names, off=("flower_1", "leaves_1"))):
        new, counts = apply(model, ("flowers",), "plate", **kwargs)
        assert counts["flowers"] == counts["leaves"] == 0
    new, _counts = apply(model, ("flowers",), "brick", colours=names)
    assert all(b.kind == "" for b in new.bricks)


def test_a_blossom_plate_on_a_stem_is_not_split_it_would_fall():
    """A 2x2 blossom plate on a 1x1 stem: four 1x1s would leave three of them loose - it stays one plate."""
    occ = np.zeros((2, 2, 3), bool)
    occ[0, 0, :2] = True
    occ[:, :, 2] = True
    model = layout_connected(occ, DEFAULT_SIZES)
    names = ["red" if b.layer == 2 else "green" for b in model.bricks]
    new, counts = apply(model, ("flowers",), "plate", colours=names)
    assert counts["flowers"] == 0
    assert [b.kind for b in new.bricks if b.layer == 2] == [""]


@pytest.fixture(scope="module")
def plant(tmp_path_factory):
    """A green 2x2 base, a red block two plates high on it (its top a blossom), a green 1x1 column beside it."""
    d = tmp_path_factory.mktemp("plant")
    base, bloom, stem = box((0, 0, 0), (16, 16, 6.4)), box((0, 0, 6.4), (16, 16, 12.8)), box((16, 0, 0), (24, 8, 12.8))
    base.visual.face_colors = stem.visual.face_colors = [35, 135, 70, 255]
    bloom.visual.face_colors = [200, 25, 30, 255]
    trimesh.util.concatenate([base, bloom, stem]).export(d / "plant.ply")
    return d / "plant.ply"


def test_pipeline_lays_flowers_by_the_input_colours(plant, tmp_path):
    s = LegoSettings(input=str(plant), size_mode="scale", size=1.0, unit="plate", colour_mode="source",
                     details=("tiles", "flowers"))
    r = Legolizer().run(s)
    kinds = [b.kind for b in r.model.bricks]
    assert kinds.count("flower_1") == 4 and kinds.count("leaves_1") == 1
    assert r.stats["details"]["flowers"] == 4 and r.stats["details"]["leaves"] == 1
    assert r.stats["floating"] == 0
    from lego_engine.palette import NAMES, snap_index
    names = [NAMES[k] for k in snap_index(np.asarray(r.colours(), float))]
    assert {n for n, b in zip(names, r.model.bricks) if b.kind == "flower_1"} == {"red"}
    assert {n for n, b in zip(names, r.model.bricks) if b.kind == "leaves_1"} == {"green"}
    from lego_engine.shop import needs
    nd = needs(r)
    assert nd[("plate", "flower plate 1x1", "red")] == 4 and nd[("plate", "leaf plate 1x1", "green")] == 1
    from lego_engine.export_manual import write_manual
    info = write_manual(r, tmp_path / "manual", pictures=False, pdf=shutil.which("pdflatex") is not None)
    tex = (tmp_path / "manual" / "manual.tex").read_text()
    assert "flower plate 1x1" in tex and "leaf plate 1x1" in tex
    if shutil.which("pdflatex"):
        assert info["pdf"]
    from lego_engine.export_stl import write_stl_stack
    m = write_stl_stack(r, tmp_path / "stack", "bricks")
    assert m


def test_artsy_keeps_its_details_when_flowers_are_added(plant):
    s = LegoSettings(input=str(plant), size_mode="scale", size=1.0, unit="plate", colour_mode="source",
                     style="artsy", details=("flowers",))
    r = Legolizer().run(s)
    assert set(r.stats["details"]) >= {"tiles", "rods", "flowers", "leaves"}
