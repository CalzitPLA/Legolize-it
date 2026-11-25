"""The settings dock: the input, its size on the grid, the bricks, the brick system and the export options.

`settings()` returns a lego_engine.pipeline.LegoSettings. `changed(level)` says what a change costs: "layout" (threshold,
shell, catalogue, pieces, colours - redone at once), "voxelize" (size, unit, up axis, sampling, system) or "load" (the
file). The window starts with shaped and special pieces and the details (tiles, rods, bars) on (the engine's and the
command line's default is bricks only, so their results stay as they were).
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PyQt5 import QtCore, QtWidgets

from lego_engine.mesh_io import UP_AXES
from lego_engine.pipeline import LegoSettings
from lego_engine.details import DETAILS, SET_DETAILS
from lego_engine.shapes import FAMILIES
from lego_engine.catalogues import CATALOGUES, SIZES, available, restrict, size_id
from lego_engine.system import BrickSystem

from .parts_dialog import PartsDialog, range_note

ALL_SIZES = SIZES
# Modes: presets for the switches that make the look - the algorithm (exact / artsy), the longest brick, the kinds of
# pieces (shaped, special, details). Choosing one sets them all; changing one of them by hand shows "custom". Which
# single parts there are is the Catalogue's business (a range and parts switched off): a mode keeps it.
MODES = {
    "bricky": dict(label="Bricky - plain bricks, as close to the part as the cells allow", style="exact", shapes=(),
                   special=False, details=(), max_length=8),
    "detailed": dict(label="Detailed - shaped and printed pieces where they fit better, smooth tops", style="exact",
                     shapes=FAMILIES, special=True, details=SET_DETAILS, max_length=8),
    "artsy": dict(label="Artsy - built with craft: axle stacks, printed details, symmetry, larger parts", style="artsy",
                  shapes=(), special=False, details=SET_DETAILS, max_length=12,
                  artsy_symmetry=True, artsy_axles=True, artsy_printed=True),
}
MODE_TIPS = {
    "bricky": "the classic look: plain bricks (or plates), nothing shaped, nothing printed",
    "detailed": "as close to the part as possible: slopes, curves, round and dome pieces where they fit, printed special "
                "pieces where nothing else does, tiles on top, round rods, bars on clips",
    "artsy": "craftsmanship before accuracy: round bodies as parts threaded on Technic axles, small details printed, "
             "mirror symmetry, no stray cells or colour specks, larger parts, tiles, rods and bars",
    "custom": "your own mix: change the mode to set all switches again",
}
FILE_FILTER = "Parts (*.stl *.STL *.step *.STEP *.stp *.STP *.obj *.ply *.off *.3mf *.glb);;All files (*)"


class SettingsPanel(QtWidgets.QWidget):
    changed = QtCore.pyqtSignal(str)
    legolize = QtCore.pyqtSignal()
    export = QtCore.pyqtSignal(str)          # "stl" | "fcstd" | "manual": the export buttons

    def __init__(self, parent=None):
        super().__init__(parent)
        d = LegoSettings()
        s = d.system
        root = QtWidgets.QVBoxLayout(self)

        g = QtWidgets.QGroupBox("Mode")
        f = QtWidgets.QVBoxLayout(g)
        self.mode = QtWidgets.QComboBox()
        for key in ("bricky", "detailed", "artsy"):
            self.mode.addItem(MODES[key]["label"].split(" - ")[0], key)
        self.mode.addItem("Custom", "custom")
        self.mode.setToolTip("presets for the bricks and pieces (below): the algorithm, the brick catalogue, the shaped, "
                             "special and detail pieces - choosing one checks and unchecks them all")
        self.mode_note = QtWidgets.QLabel()
        self.mode_note.setWordWrap(True)
        self.mode_note.setStyleSheet("QLabel { color: palette(mid); }")
        self.mode.currentIndexChanged.connect(self._mode_chosen)
        f.addWidget(self.mode)
        f.addWidget(self.mode_note)
        root.addWidget(g)
        self._applying = False

        g = QtWidgets.QGroupBox("Catalogue")
        f = QtWidgets.QVBoxLayout(g)
        row = QtWidgets.QHBoxLayout()
        self.parts_range = QtWidgets.QComboBox()
        for name, c in CATALOGUES.items():
            self.parts_range.addItem(c.label, name)
        self.parts_range.setToolTip("which parts there are: Standard - every part Legolize it can lay, to print; LEGO "
                                    "- the sizes and parts LEGO sells single; BlueBrixx - the brick and plate sizes "
                                    "of its part packs")
        self.parts_range.currentIndexChanged.connect(self._range_changed)
        self.parts_button = QtWidgets.QPushButton("Parts ...")
        self.parts_button.setToolTip("every part with a checkbox: switch single parts off (sizes, tiles, rods, bars, "
                                     "shaped pieces, Technic parts)")
        self.parts_button.clicked.connect(self.open_parts)
        row.addWidget(self.parts_range, 1)
        row.addWidget(self.parts_button)
        f.addLayout(row)
        self.range_note = QtWidgets.QLabel()
        self.range_note.setWordWrap(True)
        self.range_note.setOpenExternalLinks(True)
        self.range_note.setTextFormat(QtCore.Qt.RichText)
        self.range_note.setStyleSheet("QLabel { color: palette(mid); }")
        f.addWidget(self.range_note)
        root.addWidget(g)
        self.parts_off = set()                         # parts switched off by hand (ids of lego_engine.catalogues)

        g = QtWidgets.QGroupBox("Input")
        f = QtWidgets.QFormLayout(g)
        row = QtWidgets.QHBoxLayout()
        self.path = QtWidgets.QLineEdit()
        self.path.setPlaceholderText("an STL or STEP file")
        self.path.editingFinished.connect(lambda: self.changed.emit("load"))
        browse = QtWidgets.QToolButton()
        browse.setText("...")
        browse.clicked.connect(self.browse)
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        f.addRow("File", row)
        self.up = QtWidgets.QComboBox()
        for a in UP_AXES:
            self.up.addItem(f"{a} is up", a)
        self.up.currentIndexChanged.connect(lambda _: self.changed.emit("voxelize"))
        f.addRow("Up axis", self.up)
        self.deflection = self._dspin(0.005, 2.0, d.deflection, 3, 0.01, "load", "STEP: largest distance of the "
                                      "triangles from the surface (mm)")
        f.addRow("STEP deflection", self.deflection)
        root.addWidget(g)

        g = QtWidgets.QGroupBox("Size")
        f = QtWidgets.QFormLayout(g)
        self.size_mode = QtWidgets.QComboBox()
        self.size_mode.addItem("studs along the longest side", "studs")
        self.size_mode.addItem("scale factor (1 = mm)", "scale")
        self.size_mode.currentIndexChanged.connect(self._size_mode_changed)
        f.addRow("Size by", self.size_mode)
        self.size = self._dspin(0.01, 1000, d.size, 2, 1.0, "voxelize", "studs along the longest side, or "
                                "the scale factor")
        f.addRow("Size", self.size)
        self.unit = QtWidgets.QComboBox()
        self.unit.addItem("brick (9.6 mm)", "brick")
        self.unit.addItem("plate (3.2 mm)", "plate")
        self.unit.currentIndexChanged.connect(lambda _: self.changed.emit("voxelize"))
        f.addRow("Layer", self.unit)
        self.samples = QtWidgets.QSpinBox()
        self.samples.setRange(1, 6)
        self.samples.setValue(d.samples)
        self.samples.setToolTip("sub-samples per cell and axis: 3 measures every cell at 27 points")
        self.samples.valueChanged.connect(lambda _: self.changed.emit("voxelize"))
        f.addRow("Samples", self.samples)
        root.addWidget(g)

        g = QtWidgets.QGroupBox("Bricks")
        f = QtWidgets.QFormLayout(g)
        row = QtWidgets.QHBoxLayout()
        self.threshold = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.threshold.setRange(1, 99)
        self.threshold.setValue(int(round(d.threshold * 100)))
        self.threshold.setToolTip("how much of a cell must be material for a brick there")
        self.threshold_label = QtWidgets.QLabel(f"{d.threshold:.2f}")
        self.threshold.valueChanged.connect(self._threshold_changed)
        row.addWidget(self.threshold, 1)
        row.addWidget(self.threshold_label)
        f.addRow("Fill threshold", row)
        self.shell = QtWidgets.QSpinBox()
        self.shell.setRange(0, 20)
        self.shell.setSpecialValueText("solid")
        self.shell.setToolTip("hollow: keep only a shell this many cells thick (saves bricks)")
        self.shell.valueChanged.connect(lambda _: self.changed.emit("layout"))
        f.addRow("Shell", self.shell)
        self.thin = QtWidgets.QComboBox()
        self.thin.addItem("auto (too thin for a cell)", "auto")
        self.thin.addItem("every surface cell", "all")
        self.thin.addItem("off", "off")
        self.thin.setToolTip("sheet metal and profiles fill too little of any cell for the threshold: 'auto' adds the "
                             "surface's cells where no cell nearby is filled, 'all' adds every cell the surface passes")
        self.thin.currentIndexChanged.connect(lambda _i: self.changed.emit("layout"))
        f.addRow("Thin walls", self.thin)
        self.max_length = QtWidgets.QSpinBox()
        self.max_length.setRange(1, 12)
        self.max_length.setValue(d.max_length)
        self.max_length.valueChanged.connect(lambda _: self.changed.emit("layout"))
        f.addRow("Longest brick", self.max_length)
        self.bridge = self._dspin(0.0, 5.0, d.bridge_weight, 2, 0.25, "layout", "how strongly a brick should span "
                                  "the seams of the layer below (interlocking)")
        f.addRow("Interlock", self.bridge)
        self.snap = QtWidgets.QCheckBox("snap to brick colours")
        self.snap.setToolTip("colours from the input: the nearest colour bricks come in (else the input's own)")
        self.snap.setChecked(d.snap_colours)
        self.snap.toggled.connect(lambda _v: self.changed.emit("layout"))
        f.addRow("Input colours", self.snap)
        root.addWidget(g)

        g = QtWidgets.QGroupBox("Pieces")
        f = QtWidgets.QFormLayout(g)
        self.style = QtWidgets.QComboBox()
        self.style.addItem("exact - as close to the part as the cells allow", "exact")
        self.style.addItem("artsy - built with craft (axles, printed details, symmetry)", "artsy")
        self.style.setToolTip("artsy: round bodies as parts threaded on an axle, small details printed, mirror symmetry "
                              "where the part nearly has it, no stray cells or colour specks (lego_engine.artsy)")
        self.style.currentIndexChanged.connect(lambda _i: (self._style_changed(), self.changed.emit("layout")))
        f.addRow("Style", self.style)
        row = QtWidgets.QHBoxLayout()
        self.artsy_symmetry = QtWidgets.QCheckBox("symmetry")
        self.artsy_axles = QtWidgets.QCheckBox("axle stacks")
        self.artsy_printed = QtWidgets.QCheckBox("printed details")
        for box, tip in ((self.artsy_symmetry, "mirror planes where the part nearly has them"),
                         (self.artsy_axles, "round bodies as round parts, gears, discs, rims threaded on an axle"),
                         (self.artsy_printed, "small detailed parts (about a brick) as printed pieces")):
            box.setChecked(True)
            box.setToolTip(tip)
            box.toggled.connect(lambda _v: self.changed.emit("layout"))
            row.addWidget(box)
        f.addRow("Artsy", row)
        self._style_changed()
        grid = QtWidgets.QGridLayout()
        self.family_checks = {}
        for n, (fam, label, tip) in enumerate((
                ("slope", "slopes", "a stud cell, then a straight fall (slope 2x1, 3x1, 2x2 ...)"),
                ("curve", "curves", "curved slopes: a quarter ellipse down to a low lip, no studs (1x1 ... 4x1, 2x2)"),
                ("round", "round", "round corners - quarter disks in plan (1x1, 2x2, 3x3) - and round bricks 1x1, 2x2"),
                ("dome", "domes", "dome corners: a quarter dome - where curves meet on a round top"),
                ("inverted", "inverted", "slopes and curves upside down, for overhangs (the underside of a shape)"))):
            box = QtWidgets.QCheckBox(label)
            box.setChecked(True)
            box.setToolTip(tip + " - laid where it fits the part better than a brick")
            box.toggled.connect(lambda _v: self.changed.emit("layout"))
            self.family_checks[fam] = box
            grid.addWidget(box, n // 3, n % 3)
        f.addRow("Shaped", grid)
        grid = QtWidgets.QGridLayout()
        self.detail_checks = {}
        for n, (key, label, tip) in enumerate((
                ("tiles", "tiles", "plates with nothing on top become tiles: smooth tops (plate layers only)"),
                ("rods", "rods", "free-standing 1x1 columns (3 layers or more) become round 1x1 plates or bricks"),
                ("bars", "bars", "free-standing straight runs of 4, 5 or 7 cells become a bar (3L, 4L, 6L) held by a "
                                 "clip plate at each end"),
                ("flowers", "flowers", "for plants: tops in a blossom's colour become 1x1 flower plates, 1x1 tops in "
                                       "green leaf plates (plate layers, a coloured input) - off in every mode"))):
            box = QtWidgets.QCheckBox(label)
            box.setChecked(key in SET_DETAILS)
            box.setToolTip(tip + " - for a set-like look (lego_engine.details)")
            box.toggled.connect(lambda _v: self.changed.emit("layout"))
            self.detail_checks[key] = box
            grid.addWidget(box, 0, n)
        f.addRow("Details", grid)
        self.special = QtWidgets.QCheckBox("exact shape, printed")
        self.special.setChecked(True)
        self.special.setToolTip("where neither a brick nor a shaped piece comes close, a custom piece carries the "
                                "part's exact geometry, with studs and sockets where it joins the bricks")
        self.special.toggled.connect(lambda _v: self.changed.emit("layout"))
        f.addRow("Special pieces", self.special)
        row = QtWidgets.QHBoxLayout()
        self.special_tol = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.special_tol.setRange(5, 50)
        self.special_tol.setValue(int(round(d.special_tolerance * 100)))
        self.special_tol.setToolTip("a cell becomes special when the best brick or piece leaves more than this share "
                                    "of it wrong - lower: more special pieces, closer to the part")
        self.special_tol_label = QtWidgets.QLabel(f"{d.special_tolerance:.2f}")
        self.special_tol.valueChanged.connect(self._special_tol_changed)
        row.addWidget(self.special_tol, 1)
        row.addWidget(self.special_tol_label)
        f.addRow("Special above", row)
        root.addWidget(g)

        self.system_box = QtWidgets.QGroupBox("Brick system (mm)")
        self.system_box.setCheckable(True)
        self.system_box.setChecked(False)
        f = QtWidgets.QFormLayout(self.system_box)
        self.sys_fields = {}
        for name, label, lo, hi, step in (("pitch", "Stud pitch", 1, 50, 0.1), ("plate_height", "Plate height", 0.5, 20, 0.1),
                                          ("stud_diameter", "Stud diameter", 0.5, 20, 0.05),
                                          ("stud_height", "Stud height", 0.1, 10, 0.05),
                                          ("clearance", "Clearance per side", 0, 1, 0.01),
                                          ("socket_clearance", "Stud play (fit)", 0, 1, 0.01)):
            spin = self._dspin(lo, hi, getattr(s, name), 3, step, "voxelize" if name in ("pitch", "plate_height")
                               else "layout")
            self.sys_fields[name] = spin
            if name == "socket_clearance":
                spin.setToolTip("the radial play of a stud in what receives it - walls, tubes, posts, sockets are "
                                "all sized from it (FreeCAD's sheet 'Dimensions' lists them)")
            f.addRow(label, spin)
        self.system_box.toggled.connect(self._system_toggled)
        self._system_toggled(False)
        root.addWidget(self.system_box)

        g = QtWidgets.QGroupBox("Export")
        f = QtWidgets.QFormLayout(g)
        self.stl_mode = QtWidgets.QComboBox()
        self.stl_mode.addItem("layer slabs (plug together)", "layers")
        self.stl_mode.addItem("single bricks + parts list", "bricks")
        self.stl_mode.addItem("both", "both")
        f.addRow("STL stack", self.stl_mode)
        self.hollow_bricks = QtWidgets.QCheckBox("single bricks hollow (tubes)")
        self.hollow_bricks.setChecked(True)
        f.addRow("", self.hollow_bricks)
        self.fc_input = QtWidgets.QCheckBox("with the input")
        self.fc_input.setToolTip("the input, scaled and placed like the bricks, translucent in the document")
        self.fc_input.setChecked(True)
        f.addRow("FreeCAD", self.fc_input)
        self.fc_hollow = QtWidgets.QCheckBox("hollow undersides")
        self.fc_hollow.setChecked(True)
        self.fc_hollow.setToolTip("walls, tubes and posts sized from the stud play; off: solid bricks with a socket "
                                  "under every stud")
        f.addRow("", self.fc_hollow)
        self.with_manual = QtWidgets.QCheckBox("with every export")
        self.with_manual.setChecked(True)
        self.with_manual.setToolTip("every export also writes the building manual next to it (manual/: LaTeX, PDF, "
                                    "pictures); the toolbar's 'Building manual' writes it on its own")
        f.addRow("Manual", self.with_manual)
        self.manual_pdf = QtWidgets.QCheckBox("PDF too (pdflatex)")
        self.manual_pdf.setChecked(True)
        f.addRow("", self.manual_pdf)
        row = QtWidgets.QHBoxLayout()
        self.run_on = QtWidgets.QComboBox()
        self.run_on.setToolTip("where the exports are computed: here, or on a server over ssh (the part goes there, "
                               "the results come back)")
        servers = QtWidgets.QToolButton()
        servers.setText("Servers ...")
        servers.clicked.connect(self.edit_servers)
        row.addWidget(self.run_on, 1)
        row.addWidget(servers)
        f.addRow("Run on", row)
        self.refresh_servers()
        buttons = QtWidgets.QGridLayout()
        self.export_buttons = {}
        for n, (kind, text, tip) in enumerate((
                ("stl", "Export STL stack", "the printable stack (and the manual, if ticked)"),
                ("fcstd", "Export FreeCAD", "the FreeCAD document (and the manual, if ticked)"),
                ("manual", "Export manual", "the building manual: LaTeX and PDF, a step per layer (Ctrl+M)"))):
            b = QtWidgets.QPushButton(text)
            b.setToolTip(tip)
            b.setEnabled(False)
            b.clicked.connect(lambda _=False, k=kind: self.export.emit(k))
            self.export_buttons[kind] = b
            if kind == "manual":
                b.setStyleSheet("QPushButton { font-weight: bold; }")
                buttons.addWidget(b, 1, 0, 1, 2)
            else:
                buttons.addWidget(b, 0, n)
        f.addRow(buttons)
        root.addWidget(g)

        self.live = QtWidgets.QCheckBox("Update live")
        self.live.setChecked(True)
        self.live.setToolTip("redo the bricks at once when a setting changes (after the first run)")
        root.addWidget(self.live)
        self.go = QtWidgets.QPushButton("Legolize it")
        self.go.setMinimumHeight(34)
        self.go.setStyleSheet("QPushButton { font-weight: bold; }")
        self.go.clicked.connect(self.legolize.emit)
        root.addWidget(self.go)
        root.addStretch(1)
        # a hand-made change to a switch a mode sets shows "custom"
        linked = [self.style, self.artsy_symmetry, self.artsy_axles, self.artsy_printed, self.special, self.max_length]
        linked += list(self.family_checks.values()) + list(self.detail_checks.values())
        for w in linked:
            sig = w.currentIndexChanged if isinstance(w, QtWidgets.QComboBox) else \
                w.valueChanged if isinstance(w, QtWidgets.QSpinBox) else w.toggled
            sig.connect(self._linked_changed)
        self.unit.currentIndexChanged.connect(lambda _i: self._show_range())
        self.set_mode("detailed")                  # the window's start (shaped, special and detail pieces on)
        self._show_range()

    def _dspin(self, lo, hi, value, decimals, step, level, tip=""):
        spin = QtWidgets.QDoubleSpinBox()
        spin.setRange(lo, hi)
        spin.setDecimals(decimals)
        spin.setSingleStep(step)
        spin.setValue(value)
        spin.setKeyboardTracking(False)
        if tip:
            spin.setToolTip(tip)
        spin.valueChanged.connect(lambda _v: self.changed.emit(level))
        return spin

    def _size_mode_changed(self, _i):
        studs = self.size_mode.currentData() == "studs"
        self.size.blockSignals(True)
        self.size.setValue(16.0 if studs else 1.0)
        self.size.setDecimals(1 if studs else 3)
        self.size.setSingleStep(1.0 if studs else 0.1)
        self.size.blockSignals(False)
        self.changed.emit("voxelize")

    def set_exports_enabled(self, on: bool):
        for b in self.export_buttons.values():
            b.setEnabled(on)

    def refresh_servers(self):
        from lego_engine.remote import load_servers
        current = self.run_on.currentData()
        self.run_on.clear()
        self.run_on.addItem("this computer", "")
        for alias in load_servers():
            self.run_on.addItem(f"server {alias}", alias)
        i = self.run_on.findData(current)
        self.run_on.setCurrentIndex(max(0, i))

    def edit_servers(self):
        from lego_gui.servers import ServersDialog
        ServersDialog(self).exec_()
        self.refresh_servers()

    def set_mode(self, key: str, emit: bool = False):
        """Check and uncheck the switches of mode `key` (MODES) at once; "custom" leaves them as they are."""
        idx = self.mode.findData(key)
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(max(0, idx))
        self.mode.blockSignals(False)
        self.mode_note.setText(MODE_TIPS.get(key, ""))
        m = MODES.get(key)
        if m is None:
            return
        self._applying = True
        was = self.blockSignals(True)            # one "layout" for the whole mode, not one per box
        try:
            self.style.setCurrentIndex(max(0, self.style.findData(m["style"])))
            for fam, box in self.family_checks.items():
                box.setChecked(fam in m["shapes"])
            for k, box in self.detail_checks.items():
                box.setChecked(k in m["details"])
            self.special.setChecked(m["special"])
            self.max_length.setValue(m["max_length"])
            self.artsy_symmetry.setChecked(m.get("artsy_symmetry", True))
            self.artsy_axles.setChecked(m.get("artsy_axles", True))
            self.artsy_printed.setChecked(m.get("artsy_printed", True))
            self._style_changed()
        finally:
            self.blockSignals(was)
            self._applying = False
        if emit:
            self.changed.emit("layout")

    def _show_range(self):
        """The range's note and link, and how many of its parts are on."""
        name, unit = self.parts_range.currentData(), self.unit.currentData()
        avail = available(name, unit)
        on = len(avail - self.parts_off)
        self.parts_button.setText(f"Parts ... ({on} of {len(avail)})")
        self.range_note.setText(range_note(name))

    def _range_changed(self, _i):
        self._show_range()
        self.changed.emit("layout")

    def open_parts(self):
        """The parts dialog: the range and every part with a checkbox."""
        dlg = PartsDialog(self, self.parts_range.currentData(), self.unit.currentData(), self.parts_off)
        if dlg.exec_() == QtWidgets.QDialog.Accepted:
            self.set_parts(dlg.parts_range(), dlg.off)

    def set_parts(self, parts_range: str, off):
        """The range and the parts switched off (as the dialog gives them); one redo, the mode stays."""
        self.parts_range.blockSignals(True)
        self.parts_range.setCurrentIndex(max(0, self.parts_range.findData(parts_range)))
        self.parts_range.blockSignals(False)
        self.parts_off = set(off)
        self._show_range()
        self.changed.emit("layout")

    def _mode_chosen(self, _i):
        self.set_mode(self.mode.currentData(), emit=True)

    def _linked_changed(self, *_a):
        if not self._applying and self.mode.currentData() != "custom":
            self.mode.blockSignals(True)
            self.mode.setCurrentIndex(self.mode.findData("custom"))
            self.mode.blockSignals(False)
            self.mode_note.setText(MODE_TIPS["custom"])

    def mode_of(self, s: LegoSettings) -> str:
        """The mode whose switches `s` has, or "custom"."""
        for key, m in MODES.items():
            if (s.style == m["style"] and set(s.shapes) == set(m["shapes"]) and s.special == m["special"]
                    and set(s.details) == set(m["details"])
                    and s.max_length == m["max_length"]):
                return key
        return "custom"

    def _style_changed(self):
        on = self.style.currentData() == "artsy"
        for box in (self.artsy_symmetry, self.artsy_axles, self.artsy_printed):
            box.setEnabled(on)

    def _special_tol_changed(self, v):
        self.special_tol_label.setText(f"{v / 100:.2f}")
        self.changed.emit("layout")

    def set_studs(self, studs: float):
        """The resolution from the view: studs along the longest side (switches a scale factor to studs)."""
        for w in (self.size_mode, self.size):
            w.blockSignals(True)
        self.size_mode.setCurrentIndex(self.size_mode.findData("studs"))
        self.size.setDecimals(1)
        self.size.setSingleStep(1.0)
        self.size.setValue(float(studs))
        for w in (self.size_mode, self.size):
            w.blockSignals(False)
        self.changed.emit("voxelize")

    def _threshold_changed(self, v):
        self.threshold_label.setText(f"{v / 100:.2f}")
        self.changed.emit("layout")

    def _system_toggled(self, on):
        for w in self.sys_fields.values():
            w.setVisible(on)
            label = self.system_box.layout().labelForField(w)
            if label is not None:
                label.setVisible(on)

    def browse(self):
        start = str(Path(self.path.text()).parent) if self.path.text() else str(Path.home())
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open a part", start, FILE_FILTER)
        if path:
            self.set_input(path)

    def set_input(self, path: str):
        self.path.setText(str(Path(path).resolve()))
        self.changed.emit("load")

    def set_settings(self, s: LegoSettings):
        """Show `s` in the widgets (the command line's options)."""
        for w in self.findChildren(QtWidgets.QWidget):
            w.blockSignals(True)
        try:
            if s.input:
                self.path.setText(s.input)
            self.up.setCurrentIndex(self.up.findData(s.up))
            self.size_mode.setCurrentIndex(self.size_mode.findData(s.size_mode))
            self.size.setValue(s.size)
            self.unit.setCurrentIndex(self.unit.findData(s.unit))
            self.samples.setValue(s.samples)
            self.threshold.setValue(int(round(s.threshold * 100)))
            self.threshold_label.setText(f"{s.threshold:.2f}")
            self.shell.setValue(s.shell)
            self.thin.setCurrentIndex(max(0, self.thin.findData(s.thin_walls)))
            self.max_length.setValue(s.max_length)
            self.bridge.setValue(s.bridge_weight)
            self.snap.setChecked(s.snap_colours)
            for fam, box in self.family_checks.items():
                box.setChecked(fam in s.shapes)
            for key, box in self.detail_checks.items():
                box.setChecked(key in s.details)
            self.style.setCurrentIndex(max(0, self.style.findData(s.style)))
            self.artsy_symmetry.setChecked(s.artsy_symmetry != "off")
            self.artsy_axles.setChecked(s.artsy_axles)
            self.artsy_printed.setChecked(s.artsy_printed)
            self._style_changed()
            self.special.setChecked(s.special)
            self.special_tol.setValue(int(round(s.special_tolerance * 100)))
            self.special_tol_label.setText(f"{s.special_tolerance:.2f}")
            for name, w in self.sys_fields.items():
                w.setValue(getattr(s.system, name))
            name = s.parts_range if s.parts_range in CATALOGUES else "standard"
            self.parts_range.setCurrentIndex(self.parts_range.findData(name))
            avail = available(name, s.unit)
            have = {size_id(*z) for z in s.sizes}
            self.parts_off = {size_id(*z) for z in SIZES if size_id(*z) in avail and size_id(*z) not in have} | \
                (set(s.parts_off) & avail)
        finally:
            for w in self.findChildren(QtWidgets.QWidget):
                w.blockSignals(False)
        key = self.mode_of(s)
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(self.mode.findData(key))
        self.mode.blockSignals(False)
        self.mode_note.setText(MODE_TIPS[key])
        self._show_range()

    def settings(self, colour_mode: str = "auto", fade: str = "sunset", single: str = "red") -> LegoSettings:
        system = replace(BrickSystem(), **{k: float(w.value()) for k, w in self.sys_fields.items()})
        sizes, parts_off = restrict(self.parts_range.currentData(), self.unit.currentData(), self.parts_off)
        return LegoSettings(
            input=self.path.text().strip(), up=self.up.currentData(), size_mode=self.size_mode.currentData(),
            size=float(self.size.value()), unit=self.unit.currentData(), threshold=self.threshold.value() / 100.0,
            samples=int(self.samples.value()), shell=int(self.shell.value()), thin_walls=self.thin.currentData(),
            sizes=sizes, parts_range=self.parts_range.currentData(), parts_off=parts_off,
            max_length=int(self.max_length.value()), bridge_weight=float(self.bridge.value()),
            colour_mode=colour_mode, fade=fade or "sunset", single_colour=single or "red",
            snap_colours=self.snap.isChecked(),
            shapes=tuple(f for f in FAMILIES if self.family_checks[f].isChecked()),
            details=tuple(k for k in DETAILS if self.detail_checks[k].isChecked()),
            style=self.style.currentData(), artsy_symmetry="auto" if self.artsy_symmetry.isChecked() else "off",
            artsy_axles=self.artsy_axles.isChecked(), artsy_printed=self.artsy_printed.isChecked(),
            special=self.special.isChecked(), special_tolerance=self.special_tol.value() / 100.0,
            deflection=float(self.deflection.value()), system=system)
