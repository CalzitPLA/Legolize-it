"""The LeoCAD catalogue: every part in LeoCAD's parts library (lego_engine.ldraw_catalogue), searchable by words and
category - number, title, category, footprint, height, studs. Read only: it shows what the library has; the "LeoCAD"
range in the parts dialog is the part of it Legolize it can lay."""
from PyQt5 import QtCore, QtWidgets

from lego_engine.ldraw_catalogue import default

SHOWN = 500                          # rows at most (the whole library is ~15000 visible parts)
COLUMNS = ("Number", "Title", "Category", "Size", "Plates", "Studs")
TIPS = ("the LDraw number (the file name in the library)", "", "the !CATEGORY, else the title's first word",
        "the footprint in studs, short side first", "the height in plates (8 LDU), studs on top not counted",
        "studs on the top face")


class LeoCadDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, text: str = ""):
        super().__init__(parent)
        self.setWindowTitle("LeoCAD catalogue")
        self.resize(900, 640)
        self.cat = default()
        root = QtWidgets.QVBoxLayout(self)
        row = QtWidgets.QHBoxLayout()
        self.query = QtWidgets.QLineEdit(text)
        self.query.setPlaceholderText("words or a number, e.g. brick 2 x 4, slope 45, 3001")
        self.query.setClearButtonEnabled(True)
        row.addWidget(self.query, 1)
        self.category = QtWidgets.QComboBox()
        self.category.addItem("every category", "")
        for name, n in self.cat.categories().items():
            self.category.addItem(f"{name} ({n})", name)
        row.addWidget(self.category)
        self.hidden = QtWidgets.QCheckBox("moved and hidden too")
        row.addWidget(self.hidden)
        root.addLayout(row)
        self.table = QtWidgets.QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        for c, tip in enumerate(TIPS):
            self.table.horizontalHeaderItem(c).setToolTip(tip)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        root.addWidget(self.table, 1)
        self.count = QtWidgets.QLabel()
        root.addWidget(self.count)
        source = QtWidgets.QLabel(f"{len(self.cat)} parts - {self.cat.source}, read {self.cat.date}"
                                  + (f" ({self.cat.leocad})" if self.cat.leocad else "") + ". " + self.cat.license)
        source.setWordWrap(True)
        source.setStyleSheet("QLabel { color: palette(mid); font-size: small; }")
        root.addWidget(source)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.refresh)
        self.query.textChanged.connect(lambda _t: self.timer.start())
        self.category.currentIndexChanged.connect(lambda _i: self.refresh())
        self.hidden.toggled.connect(lambda _b: self.refresh())
        self.refresh()

    def refresh(self):
        hits = self.cat.search(self.query.text(), self.category.currentData() or None, self.hidden.isChecked(),
                               limit=None)
        shown = hits[:SHOWN]
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(shown))
        for r, p in enumerate(shown):
            vals = (p.id, p.title, p.category, f"{min(p.w, p.d)} x {max(p.w, p.d)}" if p.bbox else "",
                    f"{p.h:g}" if p.bbox else "",
                    str(p.studs) if p.studs else "")
            for c, v in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(v)
                if c == 1 and p.keywords:
                    it.setToolTip("keywords: " + ", ".join(p.keywords))
                self.table.setItem(r, c, it)
        for c in (0, 2, 3, 4, 5):
            self.table.resizeColumnToContents(c)
        self.count.setText(f"{len(hits)} parts found" + (f", the first {SHOWN} shown - narrow the search"
                                                         if len(hits) > SHOWN else ""))
        return len(hits)
