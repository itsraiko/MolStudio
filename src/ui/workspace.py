"""MolStudio navigation, local project notebook and system overview."""
from ui.preferences import t
from collections import Counter
import csv
import sys
import json
from html import escape
from pathlib import Path

from PySide6.QtCore import QProcess, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget,
    QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)


def button(label, action, name=""):
    item = QPushButton(label)
    item.setObjectName(name)
    item.clicked.connect(action)
    return item


def label(text, name=""):
    item = QLabel(text)
    item.setTextFormat(Qt.PlainText)
    item.setObjectName(name)
    return item


def card(layout, heading):
    frame = QFrame()
    frame.setObjectName("card")
    layout.addWidget(frame)
    box = QVBoxLayout(frame)
    box.setContentsMargins(18, 15, 18, 16)
    box.setSpacing(10)
    box.addWidget(label(heading, "section"))
    return box


class Projects(QWidget):
    """Remember folders and notes without altering scientific output paths."""
    def __init__(self):
        super().__init__()
        self.store = QSettings("MolStudio", "Projects")
        self.paths = self.store.value("folders", [], type=list)
        self.active = ""
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 20)
        box.addWidget(label(t("Projelerim"), "title"))
        box.addWidget(label(t("Klasörler ve notlar bu bilgisayarda saklanır. Hesaplama yolları değişmez."), "hint"))
        row = QHBoxLayout()
        box.addLayout(row)
        row.addWidget(button(t("Klasör ekle veya oluştur"), self.choose, "primary"))
        row.addWidget(button(t("Klasörü aç"), self.open_folder))
        row.addWidget(button(t("PDF raporu"), self.export))
        row.addStretch()
        self.worker = QProcess(self)
        self.worker.finished.connect(self.archive_done)
        self.worker.errorOccurred.connect(self.archive_error)
        self.pack_button = button(t("Arşivle"), lambda: self.archive("pack"))
        self.restore_button = button(t("Arşiv aç"), lambda: self.archive("restore"))
        row.insertWidget(3, self.pack_button)
        row.insertWidget(4, self.restore_button)
        self.feedback = label("", "hint")
        self.feedback.setWordWrap(True)
        box.addWidget(self.feedback)
        self.folders = QListWidget()
        self.folders.addItems(self.paths)
        box.addWidget(self.folders)
        box.addWidget(label(t("Proje notları"), "section"))
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText(t("Notlarınız otomatik kaydedilir."))
        self.notes.setEnabled(False)
        box.addWidget(self.notes, 2)
        self.notes.textChanged.connect(self.save)
        self.folders.currentTextChanged.connect(self.select)
        self.folders.setCurrentRow(0)

    def busy(self, active):
        self.pack_button.setEnabled(not active)
        self.restore_button.setEnabled(not active)

    def archive(self, mode):
        if mode == "pack":
            source = self.active
            if not source:
                self.feedback.setText(t("Önce bir klasör seçin."))
                return
            dest, _ = QFileDialog.getSaveFileName(
                self, t("Proje dışında yeni bir ZIP seçin"), source + ".zip", "ZIP (*.zip)")
            if dest and not dest.lower().endswith(".zip"):
                dest += ".zip"
        else:
            source, _ = QFileDialog.getOpenFileName(self, t("Arşiv aç"), "", "ZIP (*.zip)")
            if not source:
                return
            dest = QFileDialog.getExistingDirectory(self, t("Geri yükleme konumu"))
        if not dest:
            return
        self.busy(True)
        self.feedback.setText(t("Arşiv işlemi sürüyor…"))
        script = str(Path(__file__).with_name("project_archive.py"))
        self.worker.start(sys.executable, [script, mode, source, dest])
        if mode == "pack":
            self.worker.write(json.dumps(self.notes.toPlainText()).encode())
        self.worker.closeWriteChannel()

    def archive_error(self, error):
        if error == QProcess.FailedToStart:
            self.busy(False)
            self.feedback.setText(self.worker.errorString())

    def archive_done(self, code, status):
        self.busy(False)
        error = bytes(self.worker.readAllStandardError()).decode(errors="replace")
        output = bytes(self.worker.readAllStandardOutput())
        if code or status != QProcess.NormalExit:
            self.feedback.setText(t("Arşiv hatası") + " · " + error)
            return
        data = json.loads(output)
        if "folder" in data:
            self.add(data["folder"])
            self.notes.setPlainText(data["notes"])
        done = t("Tamamlandı") + " · " + data.get("archive", self.active)
        skipped = data.get("skipped") or []
        if skipped:
            # Atlananlari sessizce yutmuyoruz: kullanici arsivde ne
            # olmadigini bilmeli.
            head = ", ".join(skipped[:3])
            if len(skipped) > 3:
                head += f", +{len(skipped) - 3}"
            done += f" · {len(skipped)} {t('öğe atlandı')}: {head}"
        self.feedback.setText(done)

    def choose(self):
        path = QFileDialog.getExistingDirectory(self, t("Proje klasörünü seçin veya oluşturun"))
        if path:
            self.add(path)

    def add(self, path):
        if path not in self.paths:
            self.paths.insert(0, path)
            self.folders.insertItem(0, path)
        self.folders.setCurrentItem(self.folders.findItems(path, Qt.MatchExactly)[0])

    def select(self, path):
        if not path:
            return
        self.active = path
        self.paths.remove(path)
        self.paths.insert(0, path)
        self.store.setValue("folders", self.paths)
        self.notes.setEnabled(True)
        self.notes.setPlainText(self.store.value("notes/" + path, "", type=str))

    def save(self):
        if self.active:
            self.store.setValue("notes/" + self.active, self.notes.toPlainText())

    def open_folder(self):
        if not self.active or not Path(self.active).is_dir() or not QDesktopServices.openUrl(
                QUrl.fromLocalFile(self.active)):
            QMessageBox.warning(self, t("Proje"), t("Geçerli bir proje klasörü seçin."))

    def export(self):
        if not self.active:
            QMessageBox.information(self, t("Proje"), t("Önce bir klasör seçin."))
            return
        name, _ = QFileDialog.getSaveFileName(self, t("Proje raporu"), "MolStudio.pdf", "PDF (*.pdf)")
        if name:
            printer = QPrinter(QPrinter.HighResolution)
            printer.setOutputFormat(QPrinter.PdfFormat)
            printer.setOutputFileName(name)
            doc = QTextDocument()
            doc.setHtml(f"<h1>MolStudio · {escape(Path(self.active).name)}</h1>"
                        f"<p>{escape(self.active)}</p><h2>{t('Proje notları')}</h2>"
                        f"<pre style='white-space: pre-wrap'>{escape(self.notes.toPlainText())}</pre>")
            doc.print_(printer)
            if printer.printerState() == QPrinter.Error:
                QMessageBox.warning(self, "PDF", t("Rapor yazılamadı."))


class Dashboard(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 20)
        box.setSpacing(16)
        title = QHBoxLayout()
        title.addWidget(label(t("Genel bakış"), "title"))
        title.addStretch()
        title.addWidget(button(t("+  Yeni proje"), self.new_project, "primary"))
        box.addLayout(title)
        stats = QHBoxLayout()
        box.addLayout(stats)
        self.counts = {}
        for key, text in (("RUNNING", t("Çalışan")), ("QUEUED", t("Bekleyen")),
                          ("DONE", t("Tamamlanan")), ("FAILED", t("Başarısız"))):
            value = label("0", key)
            card(stats, text).addWidget(value)
            self.counts[key] = value
        row = QHBoxLayout()
        box.addLayout(row)
        jobs = card(row, t("Son işler"))
        self.jobs = QListWidget()
        self.jobs.itemActivated.connect(self.open_job)
        jobs.addWidget(self.jobs)
        jobs.addWidget(button(t("İş kuyruğunu aç"), lambda: window.tabs.setCurrentIndex(4)))
        resources = card(row, t("Sistem kullanımı"))
        grid = QGridLayout()
        resources.addLayout(grid)
        self.bars = {}
        for i, key in enumerate(("CPU", "RAM", "GPU", "VRAM")):
            bar = QProgressBar()
            bar.setObjectName("meter")
            bar.setTextVisible(False)
            bar.setFixedHeight(10)
            value = label("—")
            value.setMinimumWidth(46)
            grid.addWidget(label(key), i, 0)
            grid.addWidget(bar, i, 1)
            grid.addWidget(value, i, 2)
            self.bars[key] = bar, value
        self.env = label(t("Ortam denetleniyor…"), "hint")
        resources.addWidget(self.env)
        resources.addWidget(button(t("Kurulum ve ortam"), window._open_setup))
        recent = card(box, t("Son projeler"))
        self.recent = QListWidget()
        self.recent.setMaximumHeight(105)
        self.recent.itemActivated.connect(self.open_project)
        recent.addWidget(self.recent)
        box.addStretch()
        self.previous = None
        self.gpu = QProcess(self)
        self.gpu_timeout = QTimer(self)
        self.gpu_timeout.setSingleShot(True)
        self.gpu_timeout.timeout.connect(self.gpu.kill)
        self.gpu.finished.connect(self.gpu_result)
        self.gpu.errorOccurred.connect(self.gpu_missing)
        self.snapshot = None

    def new_project(self):
        self.window.tabs.setCurrentIndex(6)
        self.window.projects.choose()

    def open_project(self, item):
        if item.text() in self.window.projects.paths:
            self.window.projects.add(item.text())
            self.window.tabs.setCurrentIndex(6)

    def open_job(self, item):
        if self.job_ids:
            self.window.tabs.setCurrentIndex(4)
            self.window.job_panel.select_job(self.job_ids[self.jobs.row(item)])

    def refresh(self, jobs):
        states = [(j.job_id, j.label, j.status) for j in jobs]
        counts = Counter(s for _, _, s in states)
        for key, value in self.counts.items():
            value.setText(str(counts[key]))
        paths = self.window.projects.paths[:3]
        if self.snapshot != (states[:5], paths):
            self.snapshot = states[:5], paths
            self.job_ids = [j[0] for j in states[:5]]
            names = dict(RUNNING=t("Çalışıyor"), DONE=t("Tamamlandı"), FAILED=t("Hata"),
                         QUEUED=t("Bekliyor"), CANCELLED=t("İptal"))
            self.jobs.clear()
            self.jobs.addItems([f"{names.get(s, s)}   ·   {n}" for _, n, s in states[:5]]
                               or [t("Henüz kayıtlı iş yok.")])
            self.recent.clear()
            self.recent.addItems(paths or [t("Bir klasör eklemek için Yeni proje’yi seçin.")])
        self.sample()

    def meter(self, key, percent=None):
        bar, value = self.bars[key]
        bar.setValue(round(percent or 0))
        value.setText("—" if percent is None else f"%{percent:.0f}")

    def sample(self):
        try:
            fields = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
            total, idle = sum(fields), sum(fields[3:5])
            if self.previous and total > self.previous[0]:
                self.meter("CPU", 100 * (1 - (idle-self.previous[1]) / (total-self.previous[0])))
            self.previous = total, idle
            mem = {line.split()[0]: int(line.split()[1]) for line in
                   Path("/proc/meminfo").read_text().splitlines()}
            self.meter("RAM", 100 * (1 - mem["MemAvailable:"] / mem["MemTotal:"]))
        except (OSError, ValueError, KeyError, IndexError, ZeroDivisionError):
            self.meter("CPU")
            self.meter("RAM")
        if self.gpu.state() == QProcess.NotRunning:
            self.gpu_timeout.start(1800)
            self.gpu.start("nvidia-smi", ["-i", "0", "--query-gpu=utilization.gpu,memory.used,memory.total",
                                          "--format=csv,noheader,nounits"])

    def gpu_missing(self):
        self.meter("GPU")
        self.meter("VRAM")

    def gpu_result(self):
        self.gpu_timeout.stop()
        try:
            load, used, size = map(float, bytes(self.gpu.readAllStandardOutput()).split(b","))
            self.meter("GPU", load)
            self.meter("VRAM", 100 * used / size)
        except (ValueError, ZeroDivisionError):
            self.gpu_missing()


class Charts(QWidget):
    def __init__(self):
        super().__init__()
        from PySide6.QtWidgets import QComboBox
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(20, 18, 20, 18)
        self.box.addWidget(label(t("Grafikler"), "title"))
        self.box.addWidget(label(t("Başlıklı CSV veya TSV dosyalarında ortak sayısal sütunları karşılaştırın."), "hint"))
        row = QHBoxLayout()
        self.box.addLayout(row)
        row.addWidget(button(t("Dosyaları seç"), self.load, "primary"))
        self.axes = []
        for name in ("X", "Y"):
            row.addWidget(label(name))
            combo = QComboBox()
            combo.setMinimumWidth(90)
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.currentIndexChanged.connect(self.plot)
            row.addWidget(combo, 1)
            self.axes.append(combo)
        self.box.addStretch()
        self.canvas = None

    def load(self):
        paths, _ = QFileDialog.getOpenFileNames(self, t("Veri seç"), "", "Tablo (*.csv *.tsv)")
        if not paths:
            return
        try:
            import pandas as pd
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
            from matplotlib.figure import Figure
            frames = [pd.read_csv(p, sep=None, engine="python").select_dtypes("number") for p in paths]
            columns = [k for k in frames[0] if all(k in frame for frame in frames)]
            if not columns:
                raise ValueError(t("Ortak sayısal sütun bulunamadı."))
        except (ImportError, OSError, ValueError, SyntaxError, csv.Error) as exc:
            QMessageBox.warning(self, t("Grafikler"), str(exc))
            return
        if self.canvas is None:
            self.canvas = FigureCanvasQTAgg(Figure(layout="constrained"))
            self.box.takeAt(self.box.count()-1)
            self.box.addWidget(NavigationToolbar2QT(self.canvas, self))
            self.box.addWidget(self.canvas, 1)
        self.data = list(zip(paths, frames))
        for i, combo in enumerate(self.axes):
            combo.blockSignals(True)
            combo.clear()
            if not i:
                combo.addItem(t("Satır"))
            combo.addItems(columns)
            combo.setCurrentIndex(1 if len(columns) > 1 else 0)
            combo.blockSignals(False)
        self.plot()

    def plot(self):
        if self.canvas is None:
            return
        x, y = self.axes
        fig = self.canvas.figure
        fig.clear()
        ax = fig.subplots()
        for name, frame in self.data:
            values = frame[x.currentText()] if x.currentIndex() else frame.index + 1
            ax.plot(values, frame[y.currentText()], label=Path(name).name)
        ax.set(xlabel=x.currentText(), ylabel=y.currentText())
        ax.grid(alpha=.18)
        ax.legend()
        self.canvas.draw_idle()
