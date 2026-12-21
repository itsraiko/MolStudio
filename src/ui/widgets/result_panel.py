from ui.preferences import t
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QPushButton,
    QAbstractItemView,
    QInputDialog,
)
from PySide6.QtCore import Signal

class ResultPanel(QWidget):
    ligand_selected = Signal(str, str)  # receptor_path, ligand_path

    def __init__(self):
        super().__init__()
        self.setMinimumWidth(300)
        self._receptor_path = ""  # config'ten gelecek
        # ligand -> {"poses": [{"pose": int, "affinity": float, "path": str}], "selected": int}
        self._entries: dict[str, dict] = {}
        self._rows: list[str] = []
        self._suppress_selection = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Ligand", t("En İyi Affinity"), t("Seçili Poz")])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        layout.addWidget(self.table)

        self.btn_sort = QPushButton(t("Skora göre sırala (en iyi önce)"))
        layout.addWidget(self.btn_sort)

        self.btn_sort.clicked.connect(self.sort_by_affinity)
        self.table.cellClicked.connect(self.on_cell_clicked)
        self.table.itemSelectionChanged.connect(self.on_selection_changed)

    def set_receptor_path(self, path: str):
        self._receptor_path = path

    # ---- MM-GBSA / MD'ye aktarim ----
    def best_poses(self, top_n: int | None = None) -> list[tuple[str, str]]:
        """
        Her ligandin secili pozunu (ligand, poz dosyasi) olarak dondur.

        Siralama her zaman afiniteye gore: tabloda kullanici baska bir
        siralama birakmis olabilir, ama "ilk N" demek skora gore ilk N
        demektir, ekranda ilk N satir degil.
        """
        rows: list[tuple[float, str, str]] = []
        for ligand, entry in self._entries.items():
            poses = entry.get("poses") or []
            if not poses:
                continue
            idx = entry.get("selected", 0)
            if not (0 <= idx < len(poses)):
                idx = 0
            pose = poses[idx]
            rows.append((float(pose["affinity"]), ligand, str(pose["path"])))
        rows.sort(key=lambda r: r[0])
        if top_n is not None:
            rows = rows[:top_n]
        return [(ligand, path) for _, ligand, path in rows]

    def current_pose(self) -> tuple[str, str] | None:
        """Tabloda secili satirin (ligand, poz dosyasi) ikilisi."""
        r = self.table.currentRow()
        if not (0 <= r < len(self._rows)):
            return None
        ligand = self._rows[r]
        entry = self._entries.get(ligand) or {}
        poses = entry.get("poses") or []
        if not poses:
            return None
        idx = entry.get("selected", 0)
        if not (0 <= idx < len(poses)):
            idx = 0
        return ligand, str(poses[idx]["path"])

    def ligand_count(self) -> int:
        return len(self._entries)

    def clear(self):
        self._suppress_selection = True
        self._entries.clear()
        self._rows.clear()
        self.table.setRowCount(0)
        self.table.clearSelection()
        self._suppress_selection = False

    def add_result(self, ligand, affinity, pose, path):
        prev_index = self.table.currentRow()
        prev_ligand = self._rows[prev_index] if 0 <= prev_index < len(self._rows) else None

        affinity_val = float(affinity)
        pose_val = int(pose)
        entry = self._entries.get(ligand)
        selection_changed = False
        new_pose = {"pose": pose_val, "affinity": affinity_val, "path": path}
        if entry is None:
            entry = {"poses": [new_pose], "selected": 0}
            self._entries[ligand] = entry
            self._rows.append(ligand)
            self.table.insertRow(self.table.rowCount())
            selection_changed = True
        else:
            entry["poses"].append(new_pose)
            selected_idx = entry.get("selected", 0)
            if entry["poses"][selected_idx]["affinity"] > affinity_val:
                entry["selected"] = len(entry["poses"]) - 1
                selection_changed = True

        self._suppress_selection = True
        try:
            self._refresh_table()
            if prev_ligand and prev_ligand in self._rows:
                self.table.selectRow(self._rows.index(prev_ligand))
            else:
                self.table.clearSelection()
        finally:
            self._suppress_selection = False

        if selection_changed and prev_ligand == ligand:
            self._emit_selected_row(self.table.currentRow())

    def sort_by_affinity(self):
        if not self._rows:
            return
        prev_index = self.table.currentRow()
        prev_ligand = self._rows[prev_index] if 0 <= prev_index < len(self._rows) else None
        self._rows.sort(key=self._best_affinity_for_ligand)
        self._suppress_selection = True
        try:
            self._refresh_table()
            if prev_ligand and prev_ligand in self._rows:
                self.table.selectRow(self._rows.index(prev_ligand))
            else:
                self.table.clearSelection()
        finally:
            self._suppress_selection = False

    def on_cell_clicked(self, row, column):
        self.table.selectRow(row)
        if column == 2:
            self._open_pose_selector(row)

    def on_selection_changed(self):
        if self._suppress_selection:
            return
        indexes = self.table.selectionModel().selectedRows()
        if not indexes:
            return
        self._emit_selected_row(indexes[0].row())

    def _open_pose_selector(self, row: int):
        if row < 0 or row >= len(self._rows):
            return
        ligand = self._rows[row]
        entry = self._entries.get(ligand)
        if not entry:
            return
        poses = entry["poses"]
        if not poses:
            return
        items = [
            f"Pose {pose['pose']} | Affinity {pose['affinity']:.2f}"
            for pose in poses
        ]
        current = entry.get("selected", 0)
        selection, ok = QInputDialog.getItem(
            self,
            f"{ligand} " + t("Poz Seç"),
            t("Görüntülenecek pozu seçin:"),
            items,
            current,
            False,
        )
        if not ok:
            return
        try:
            new_index = items.index(selection)
        except ValueError:
            return
        entry["selected"] = new_index
        self._refresh_table_row(row)
        self._emit_selected_row(row)

    def _emit_selected_row(self, row: int):
        if not self._receptor_path or row >= len(self._rows):
            return
        ligand = self._rows[row]
        entry = self._entries.get(ligand)
        if not entry:
            return
        poses = entry.get("poses", [])
        if not poses:
            return
        selected_idx = entry.get("selected", 0)
        selected_idx = max(0, min(selected_idx, len(poses) - 1))
        ligand_path = poses[selected_idx]["path"]
        self.ligand_selected.emit(self._receptor_path, ligand_path)

    def _refresh_table(self):
        self.table.setRowCount(len(self._rows))
        for row, ligand in enumerate(self._rows):
            entry = self._entries.get(ligand, {})
            self._write_row(row, ligand, entry)

    def _refresh_table_row(self, row: int):
        if row < 0 or row >= len(self._rows):
            return
        ligand = self._rows[row]
        entry = self._entries.get(ligand, {})
        self._write_row(row, ligand, entry)

    def _write_row(self, row: int, ligand: str, entry: dict):
        best_affinity = self._best_affinity_for_entry(entry)
        selected_pose_text = self._selected_pose_text(entry)
        self.table.setItem(row, 0, QTableWidgetItem(ligand))
        self.table.setItem(row, 1, QTableWidgetItem(best_affinity))
        self.table.setItem(row, 2, QTableWidgetItem(selected_pose_text))

    def _best_affinity_for_entry(self, entry: dict) -> str:
        poses = entry.get("poses") or []
        if not poses:
            return "-"
        best = min(poses, key=lambda p: p["affinity"])
        return f"{best['affinity']:.2f}"

    def _best_affinity_for_ligand(self, ligand: str) -> float:
        entry = self._entries.get(ligand)
        poses = entry.get("poses") if entry else None
        if not poses:
            return float("inf")
        best = min(poses, key=lambda p: p["affinity"])
        return best["affinity"]

    def _selected_pose_text(self, entry: dict) -> str:
        poses = entry.get("poses") or []
        if not poses:
            return "-"
        selected_idx = entry.get("selected", 0)
        selected_idx = max(0, min(selected_idx, len(poses) - 1))
        pose = poses[selected_idx]
        return f"Pose {pose['pose']} (Affinity {pose['affinity']:.2f})"
