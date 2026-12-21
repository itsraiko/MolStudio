"""
İş kuyruğu paneli: diskteki işleri listeler, loglarını gösterir.

Panel durumu kendi tutmaz; saniyede bir diski okur. Böylece GUI kapalıyken
ilerleyen ya da ölen bir iş, açıldığında doğru görünür.
"""
from __future__ import annotations

from ui.preferences import t
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPlainTextEdit, QPushButton,
    QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core.jobs import CANCELLED, DONE, FAILED, Job, JobManager, QUEUED, RUNNING
from ui import theme

KIND_LABEL = {
    "af3": "AlphaFold3",
    "mmgbsa": "MM-GBSA",
    "md": "MD",
    "setup": "Kurulum",
    "docking": "Docking",
}


def human_time(secs: float) -> str:
    secs = int(secs)
    if secs < 60:
        return f"{secs} sn"
    if secs < 3600:
        return f"{secs // 60} dk {secs % 60} sn"
    return f"{secs // 3600} sa {(secs % 3600) // 60} dk"


class JobPanel(QWidget):
    job_finished = Signal(str, bool)     # job_id, başarılı mı

    def __init__(self, manager: JobManager, mode: str = "dark"):
        super().__init__()
        self.manager = manager
        # Durum renkleri temaya bağlı: aynı yeşil beyaz zeminde okunurken
        # koyu zeminde soluyor.
        self._status_color = theme.status_colors(mode)
        self._known_status: dict[str, str] = {}
        self._selected: str | None = None
        self._log_offset = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.lbl_summary = QLabel("—")
        self.btn_cancel = QPushButton(t("İptal et"))
        self.btn_open = QPushButton(t("Dizini aç"))
        self.btn_purge = QPushButton(t("Bitenleri temizle"))
        for b in (self.btn_cancel, self.btn_open, self.btn_purge):
            b.setEnabled(False)
        self.btn_purge.setEnabled(True)
        bar.addWidget(self.lbl_summary, 1)
        bar.addWidget(self.btn_cancel)
        bar.addWidget(self.btn_open)
        bar.addWidget(self.btn_purge)
        root.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([t("Tür"), t("İş"), t("Durum"), t("Süre"), t("Ayrıntı")])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setMinimumWidth(460)
        split.addWidget(self.table)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        mono = QFont("monospace")
        mono.setStyleHint(QFont.Monospace)
        mono.setPointSize(9)
        self.log.setFont(mono)
        self.log.setPlaceholderText(t("Bir iş seçin; logu burada akar."))
        split.addWidget(self.log)
        split.setSizes([520, 760])
        root.addWidget(split, 1)

        self.table.itemSelectionChanged.connect(self._on_select)
        self.btn_cancel.clicked.connect(self._on_cancel)
        self.btn_open.clicked.connect(self._on_open)
        self.btn_purge.clicked.connect(self._on_purge)

        self.timer = QTimer(self)
        self.timer.setInterval(1500)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    # ---- veri ----
    def _jobs(self) -> list[Job]:
        return self.manager.all()

    def refresh(self):
        jobs = self._jobs()
        keep = self._selected

        self.table.setRowCount(len(jobs))
        n_running = 0
        for r, job in enumerate(jobs):
            st = job.status
            if st == RUNNING:
                n_running += 1

            # Durum değiştiyse bir kez haber ver (paneller sonucu yükler).
            prev = self._known_status.get(job.job_id)
            if prev in (None, QUEUED, RUNNING) and st in (DONE, FAILED):
                if prev is not None:
                    self.job_finished.emit(job.job_id, st == DONE)
            self._known_status[job.job_id] = st

            cells = [
                KIND_LABEL.get(job.kind, job.kind),
                job.label,
                st,
                human_time(job.elapsed()),
                job.status_detail,
            ]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c == 2:
                    item.setForeground(self._status_color.get(st, QColor("#8a8a8a")))
                item.setData(Qt.UserRole, job.job_id)
                self.table.setItem(r, c, item)

            if keep and job.job_id == keep:
                self.table.selectRow(r)

        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.lbl_summary.setText(
            t("{} iş · {} koşuyor").format(len(jobs), n_running) if jobs else t("Kuyruk boş")
        )
        self._refresh_log()

    def _current_job(self) -> Job | None:
        if not self._selected:
            return None
        return self.manager.get(self._selected)

    def _on_select(self):
        items = self.table.selectedItems()
        new_id = items[0].data(Qt.UserRole) if items else None
        if new_id != self._selected:
            self._selected = new_id
            self.log.clear()
            self._log_offset = 0
        job = self._current_job()
        self.btn_cancel.setEnabled(bool(job and job.active))
        self.btn_open.setEnabled(bool(job))
        self._refresh_log()

    def _refresh_log(self):
        """
        Logu artımlı oku.

        Her yenilemede dosyanın tamamını yeniden yazmak, kullanıcının
        kaydırma konumunu her 1.5 saniyede bir başa atıyordu; onun yerine
        yalnızca yeni baytları ekliyoruz.
        """
        job = self._current_job()
        if not job:
            return
        path = job.log_path
        try:
            size = path.stat().st_size
        except OSError:
            return
        if size < self._log_offset:        # log sıfırlanmış (iş yeniden başladı)
            self.log.clear()
            self._log_offset = 0
        if size == self._log_offset:
            return
        try:
            with path.open("r", errors="ignore") as fh:
                fh.seek(self._log_offset)
                chunk = fh.read()
                self._log_offset = fh.tell()
        except OSError:
            return
        if not chunk:
            return
        sb = self.log.verticalScrollBar()
        at_bottom = sb.value() >= sb.maximum() - 4
        self.log.appendPlainText(chunk.rstrip("\n"))
        if at_bottom:
            sb.setValue(sb.maximum())

    # ---- eylemler ----
    def _on_cancel(self):
        job = self._current_job()
        if not job:
            return
        if QMessageBox.question(
            self, t("İptal"), f"'{job.label}' " + t("durdurulsun mu?") + "\n"
            + t("Koşan süreç ve alt süreçleri sonlandırılır; şimdiye kadar "
                "yazılmış dosyalar silinmez.")
        ) != QMessageBox.Yes:
            return
        job.cancel()
        self.refresh()

    def _on_open(self):
        job = self._current_job()
        if not job:
            return
        target = Path(job.outdir) if job.outdir and Path(job.outdir).is_dir() else job.dir
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _on_purge(self):
        active = sum(1 for j in self._jobs() if j.active)
        total = len(self._jobs())
        if total - active == 0:
            QMessageBox.information(self, t("Temizle"), t("Silinecek bitmiş iş yok."))
            return
        if QMessageBox.question(
            self, t("Temizle"),
            f"{total - active} " + t("bitmiş işin kaydı silinsin mi?") + "\n"
            + t("Sonuç dizinlerine dokunulmaz, yalnızca kuyruk kaydı ve log "
                "silinir.")
        ) != QMessageBox.Yes:
            return
        n = self.manager.purge_finished()
        self._selected = None
        self.log.clear()
        self.refresh()
        QMessageBox.information(self, t("Temizle"), f"{n} " + t("iş kaydı silindi."))

    def set_theme(self, mode: str):
        self._status_color = theme.status_colors(mode)
        self.refresh()

    def select_job(self, job_id: str):
        """Yeni kurulan bir işi seçili hale getir (panel onu açar)."""
        self._known_status.setdefault(job_id, QUEUED)
        self._selected = job_id
        self.refresh()
