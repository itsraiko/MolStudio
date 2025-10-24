from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QPushButton,
    QAbstractItemView,
)
from PySide6.QtCore import Signal

class ResultPanel(QWidget):
    ligand_selected = Signal(str, str)  # receptor_path, ligand_path

    def __init__(self):
        super().__init__()
        self.setMinimumWidth(300)
        self._receptor_path = ""  # config'ten gelecek
        self.data = []  # (ligand, affinity, pose, path)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Ligand", "Affinity", "Pose"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        layout.addWidget(self.table)

        self.btn_sort = QPushButton("Skora Göre Sırala (En İyi → En Kötü)")
        layout.addWidget(self.btn_sort)

        self.btn_sort.clicked.connect(self.sort_by_affinity)
        self.table.cellClicked.connect(self.on_select)
        self.table.itemSelectionChanged.connect(self.on_selection_changed)

    def set_receptor_path(self, path: str):
        self._receptor_path = path

    def clear(self):
        self.data.clear()
        self.table.setRowCount(0)

    def add_result(self, ligand, affinity, pose, path):
        self.data.append((ligand, float(affinity), int(pose), path))
        row = self.table.rowCount()
        self.table.insertRow(row)
        self._write_row(row, self.data[row])
        if row == 0:
            self.table.selectRow(0)

    def sort_by_affinity(self):
        if not self.data:
            return
        # Küçük (daha iyi) skordan büyüğe
        self.data.sort(key=lambda x: x[1])
        # Tabloyu mevcut satırlar üzerinden güncelle
        self.table.setRowCount(len(self.data))
        for row, entry in enumerate(self.data):
            self._write_row(row, entry)
        if self.data:
            self.table.selectRow(0)

    def on_select(self, row, col):
        self.table.selectRow(row)

    def on_selection_changed(self):
        indexes = self.table.selectionModel().selectedRows()
        if not indexes:
            return
        self._emit_selected_row(indexes[0].row())

    def _emit_selected_row(self, row: int):
        if not self._receptor_path or row >= len(self.data):
            return
        ligand_path = self.data[row][3]
        self.ligand_selected.emit(self._receptor_path, ligand_path)

    def _write_row(self, row: int, entry: tuple[str, float, int, str]):
        lig, aff, pose, _ = entry
        self.table.setItem(row, 0, QTableWidgetItem(lig))
        self.table.setItem(row, 1, QTableWidgetItem(f"{aff:.2f}"))
        self.table.setItem(row, 2, QTableWidgetItem(str(pose)))
