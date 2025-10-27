from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QSplitter,
    QHBoxLayout,
    QVBoxLayout,
    QPushButton,
    QMessageBox,
    QProgressBar,
    QLabel,
)
from PySide6.QtCore import Qt, QTimer
from ui.widgets.param_panel import ParamPanel
from ui.widgets.result_panel import ResultPanel
from ui.widgets.viewer_3d import Viewer3D
from ui.widgets.viewer_2d import Viewer2D
from core.config import Config
from core.runner import DockRunner
import time

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Vina-CUDA GUI v2 — 3 Panel Görünüm")
        self.resize(1600, 900)

        self.config = Config.load()

        central = QWidget()
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(12, 12, 12, 12)
        root_layout.setSpacing(12)
        self.setCentralWidget(central)

        # Üst: Kontroller (Yolu Doğrula + Docking Başlat)
        self.btn_validate = QPushButton("Yolu Doğrula")
        self.btn_run = QPushButton("Docking Başlat")
        self.btn_run.setEnabled(False)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Hazır")
        self.progress_bar.setMinimumWidth(240)
        self.elapsed_label = QLabel("Süre: 0 sn")
        self.elapsed_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.elapsed_label.setMinimumWidth(140)
        self.elapsed_timer = QTimer(self)
        self.elapsed_timer.setInterval(1000)
        self.elapsed_timer.timeout.connect(self.update_elapsed_label)
        self._run_start_time: float | None = None
        control_container = QWidget()
        control_layout = QHBoxLayout(control_container)
        control_layout.setContentsMargins(0, 0, 0, 0)
        control_layout.setSpacing(16)

        buttons_layout = QHBoxLayout()
        buttons_layout.setContentsMargins(0, 0, 0, 0)
        buttons_layout.setSpacing(8)
        buttons_layout.addWidget(self.btn_validate)
        buttons_layout.addWidget(self.btn_run)

        status_layout = QVBoxLayout()
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(4)
        status_layout.addWidget(self.progress_bar)
        status_layout.addWidget(self.elapsed_label)
        status_layout.addStretch()

        control_layout.addLayout(buttons_layout)
        control_layout.addStretch()
        control_layout.addLayout(status_layout)
        root_layout.addWidget(control_container)

        # Parametreler ve sonuç panelleri yerleşimi
        content_split = QSplitter(Qt.Vertical)
        content_split.setChildrenCollapsible(False)
        content_split.setHandleWidth(6)

        self.param_panel = ParamPanel(self.config)
        self.param_panel.setMinimumHeight(240)
        content_split.addWidget(self.param_panel)

        panels_split = QSplitter(Qt.Horizontal)
        panels_split.setChildrenCollapsible(False)
        panels_split.setHandleWidth(6)
        self.result_panel = ResultPanel()
        self.viewer3d = Viewer3D()
        self.viewer2d = Viewer2D()
        self.viewer3d.setMinimumWidth(520)
        self.viewer2d.setMinimumWidth(360)
        panels_split.addWidget(self.result_panel)
        panels_split.addWidget(self.viewer3d)
        panels_split.addWidget(self.viewer2d)
        panels_split.setSizes([360, 880, 420])
        content_split.addWidget(panels_split)
        content_split.setSizes([260, 640])

        root_layout.addWidget(content_split, 1)

        # Runner
        self.runner = DockRunner(self)
        self.runner.sig_result_row.connect(self.on_result_row)
        self.runner.sig_finished.connect(self.on_finished)
        self.runner.sig_progress.connect(self.on_progress)

        # Signals
        self.btn_validate.clicked.connect(self.on_validate)
        self.btn_run.clicked.connect(self.on_run)
        self.result_panel.ligand_selected.connect(self.update_viewers)

        # Başlangıçta receptor path'i result panel'e ver
        self.result_panel.set_receptor_path(self.config.receptor or "")

    # ── actions ─────────────────────────────────────────────
    def on_validate(self):
        ok, msg = self.param_panel.validate_all()
        QMessageBox.information(self, "Doğrulama", msg)
        self.btn_run.setEnabled(ok)
        if ok:
            # receptor yolunu güncelle
            self.result_panel.set_receptor_path(self.config.receptor or "")

    def on_run(self):
        params = self.param_panel.collect()
        if not params:
            QMessageBox.warning(self, "Hata", "Parametreler eksik.")
            return
        self.result_panel.clear()
        self.btn_run.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("0%")
        self.result_panel.set_receptor_path(params["receptor"])
        self._run_start_time = time.monotonic()
        self.update_elapsed_label()
        self.elapsed_timer.start()
        self.runner.start_run(params)

    def on_result_row(self, ligand_name: str, affinity: float, pose: int, out_path: str):
        self.result_panel.add_result(ligand_name, affinity, pose, out_path)

    def on_finished(self, ok: bool, msg: str):
        total_secs = 0.0
        if self.elapsed_timer.isActive():
            self.elapsed_timer.stop()
        if self._run_start_time is not None:
            total_secs = max(0.0, time.monotonic() - self._run_start_time)
        self._run_start_time = None
        if total_secs:
            self.elapsed_label.setText(f"Süre: {int(total_secs)} sn")
        else:
            self.elapsed_label.setText("Süre: 0 sn")
        msg_with_time = msg
        if total_secs:
            msg_with_time = f"{msg}\nToplam süre: {total_secs:.1f} sn"
        QMessageBox.information(self, "Bitti", msg_with_time)
        self.btn_run.setEnabled(True)

    def update_viewers(self, receptor_path, ligand_path):
        self.viewer3d.show_complex(receptor_path, ligand_path)
        self.viewer2d.show_interaction_map(receptor_path, ligand_path)

    def on_progress(self, processed: int, total: int):
        if total <= 0:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(0)
            self.progress_bar.setFormat("0/0 (0%)")
            return
        percent = int(round((processed / total) * 100)) if total else 0
        percent = max(0, min(100, percent))
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(percent)
        self.progress_bar.setFormat(f"{processed}/{total} (%p%)")

    def update_elapsed_label(self):
        if self._run_start_time is None:
            self.elapsed_label.setText("Süre: 0 sn")
            return
        elapsed = max(0, int(time.monotonic() - self._run_start_time))
        self.elapsed_label.setText(f"Süre: {elapsed} sn")
