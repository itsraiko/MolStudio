"""
Ana pencere: Docking | AlphaFold3 | MM-GBSA | MD | İşler.

Docking sekmesi eskisi gibi arayüz içinde, bir QThread'de koşuyor; tarama
dakikalar sürüyor ve kullanıcı sonucu burada görmek istiyor.

AF3, MM-GBSA ve MD ise kuyruğa iş atıyor: bunlar saatler, bazen günler süren
işler ve arayüzün ömrüne bağlı olmamaları gerekiyor. Üç panel de hesabı
kendisi yapmaz, bir run.sh üretip ayrı bir oturumda başlatır (bkz. core/jobs.py).
"""
from pathlib import Path
import time

from PySide6.QtCore import QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QProgressBar,
    QPushButton, QPlainTextEdit, QScrollArea, QSizePolicy, QSplitter,
    QTabWidget, QVBoxLayout, QWidget,
)

from core.config import Config
from core.jobs import JobManager
from core.runner import DockRunner
from ui.widgets.af3_panel import AF3Panel
from ui.widgets.job_panel import JobPanel
from ui.widgets.md_panel import MDPanel
from ui.widgets.mmgbsa_panel import MMGBSAPanel
from ui.widgets.param_panel import ParamPanel
from ui.widgets.result_panel import ResultPanel
from ui.widgets.viewer_2d import Viewer2D
from ui.widgets.env_banner import EnvBanner, start_env_check
from ui.widgets.viewer_3d import Viewer3D
from ui import theme


APP_NAME = "MolStudio"
TAGLINE = "Integrated Molecular Modeling Suite"


def _molecule_icon(color: str) -> QIcon:
    pixmap = QPixmap(96, 96)
    pixmap.fill(Qt.transparent)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(color), 7))
        painter.setBrush(QColor(color))
        center = QPoint(46, 49)
        for atom in (QPoint(16, 23), QPoint(80, 28), QPoint(39, 81)):
            painter.drawLine(center, atom)
            painter.drawEllipse(atom, 9, 9)
        painter.drawEllipse(center, 13, 13)
    return QIcon(pixmap)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} — {TAGLINE}")
        area = self.screen().availableGeometry()
        self.resize(min(1680, area.width() - 40), min(980, area.height() - 72))
        # Her sekme kaydırılabilir olduğu için pencere bundan küçültülse de
        # hiçbir şey kırpılmıyor; bu yalnızca makul bir alt sınır.
        self.setMinimumSize(900, 560)

        self.config = Config.load()
        self.jobs = JobManager()

        self.tabs = QTabWidget()
        self.tabs.tabBar().setObjectName("navigation")
        brand = QWidget()
        brand.setToolTip(TAGLINE)
        row = QHBoxLayout(brand)
        row.setContentsMargins(12, 0, 18, 0)
        row.setSpacing(6)
        self.brand_icon = QLabel()
        self.wordmark = QLabel()
        self.wordmark.setObjectName("brand")
        row.addWidget(self.brand_icon)
        row.addWidget(self.wordmark)
        self.tabs.setCornerWidget(brand, Qt.TopLeftCorner)
        self.theme_button = QPushButton()
        self.theme_button.setObjectName("themeSwitch")
        self.theme_button.clicked.connect(self._toggle_theme)
        self.tabs.setCornerWidget(self.theme_button, Qt.TopRightCorner)
        self._update_brand_and_theme()

        # Ortam bandi sekmelerin USTUNDE: eksik bir arac, kullanici o
        # sekmeye girip isi baslatmadan once gorunsun.
        self.env_banner = EnvBanner()
        self.env_banner.open_setup.connect(self._open_setup)
        central = QWidget()
        cv = QVBoxLayout(central)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        cv.addWidget(self.env_banner)
        cv.addWidget(self.tabs, 1)
        self.setCentralWidget(central)

        # ---- paneller ----
        self.param_panel = ParamPanel(self.config)
        self.result_panel = ResultPanel()
        self.viewer3d = Viewer3D()
        self.viewer2d = Viewer2D()
        self.job_panel = JobPanel(self.jobs, self.config.theme)
        self.af3_panel = AF3Panel(self.config, self.jobs)
        self.gbsa_panel = MMGBSAPanel(self.config, self.jobs)
        self.md_panel = MDPanel(self.config, self.jobs)

        self.tabs.addTab(self._build_docking_tab(), "Docking")
        # AF3 ve MD panelleri uzun formlar: pencere kısaldığında satırlar
        # kırpılmasın diye kaydırma alanına konuyor. İş kuyruğu ve docking
        # kendi içinde zaten esniyor, onlar sarılmıyor.
        self.tabs.addTab(_scrollable(self.af3_panel), "AlphaFold3")
        self.tabs.addTab(_scrollable(self.gbsa_panel), "MM-GBSA")
        self.tabs.addTab(_scrollable(self.md_panel), "MD")
        self.tabs.addTab(self.job_panel, "İşler")
        self._jobs_tab_index = 4

        # ---- docking koşucusu ----
        self.runner = DockRunner(self)
        self.runner.sig_result_row.connect(self.on_result_row)
        self.runner.sig_finished.connect(self.on_finished)
        self.runner.sig_progress.connect(self.on_progress)
        self.runner.sig_log.connect(self.on_log)

        # ---- paneller arası bağlantılar ----
        self.result_panel.ligand_selected.connect(self.update_viewers)
        for panel in (self.af3_panel, self.gbsa_panel, self.md_panel):
            panel.job_created.connect(self._on_job_created)
        self.af3_panel.receptor_ready.connect(self._use_af3_structure)
        self.job_panel.job_finished.connect(self._on_job_finished)

        self._build_menu()
        self.result_panel.set_receptor_path(self.config.receptor or "")
        self.statusBar().showMessage("Ortam denetleniyor…")
        self._refresh_job_tab_title()

        # Denetim ~3 saniye suruyor (her arac icin bir alt surec); pencere
        # bunu beklemiyor. İş parçacığına referans tutuluyor, yoksa cop
        # toplayici onu kosarken yok ediyor.
        self._env_thread, self._env_worker = start_env_check(self, self.config)
        self._env_worker.done.connect(self._on_env_checked)
        self._job_title_timer = QTimer(self)
        self._job_title_timer.setInterval(2000)
        self._job_title_timer.timeout.connect(self._refresh_job_tab_title)
        self._job_title_timer.start()

    def _fit_param_area(self):
        want = self.param_panel.sizeHint().height() + 14
        avail = max(240, self._content_split.height())
        top = min(want, int(avail * 0.55))
        self._param_scroll.setMaximumHeight(want)
        self._content_split.setSizes([top, max(200, avail - top)])

    def _build_menu(self):
        view = self.menuBar().addMenu("Görünüm")
        for label, mode in (("Koyu tema", "dark"), ("Açık tema", "light")):
            act = view.addAction(label)
            act.setCheckable(True)
            act.setChecked(self.config.theme == mode)
            act.triggered.connect(lambda _=False, m=mode: self._set_theme(m))
            setattr(self, f"_act_theme_{mode}", act)

        tools = self.menuBar().addMenu("Araçlar")
        act_setup = tools.addAction("Kurulum ve ortam…")
        act_setup.setShortcut("Ctrl+K")
        act_setup.triggered.connect(self._open_setup)
        act_recheck = tools.addAction("Ortamı yeniden denetle")
        act_recheck.triggered.connect(self._recheck_env)

    def _on_env_checked(self, checks):
        """Denetim bitti: bandi guncelle, durum cubuguna ozet yaz."""
        from core.preflight import missing

        self._env_checks = checks
        miss = missing(checks)
        self.env_banner.show_report(checks)
        if miss:
            self.statusBar().showMessage(
                f"{len(miss)} araç eksik: " + ", ".join(c.name for c in miss)
            )
        else:
            self.statusBar().showMessage(
                f"Ortam tamam ({len(checks)} araç)", 8000
            )

    def _recheck_env(self):
        """Kurulumdan sonra elle yeniden denetim."""
        self.statusBar().showMessage("Ortam denetleniyor…")
        self._env_thread, self._env_worker = start_env_check(self, self.config)
        self._env_worker.done.connect(self._on_env_checked)

    def _open_setup(self):
        """Butun kurulum dugmelerini tek pencerede gosterir."""
        from ui.widgets.setup_dialog import SetupDialog

        dlg = SetupDialog(self.config, self.jobs, self)
        dlg.job_created.connect(self._on_job_created)
        dlg.job_created.connect(
            lambda _=None: self.tabs.setCurrentIndex(self._jobs_tab_index)
        )
        dlg.exec()
        # Kurulum isleri arka planda surerken bile yeniden tarama ucuz ve
        # kullaniciya nerede kaldigini gosteriyor.
        self._recheck_env()

    def _toggle_theme(self):
        self._set_theme("dark" if self.config.theme == "light" else "light")

    def _update_brand_and_theme(self):
        colors = theme.THEMES.get(self.config.theme, theme.DARK)
        icon = _molecule_icon(colors["accent"])
        self.setWindowIcon(icon)
        self.brand_icon.setPixmap(icon.pixmap(QSize(26, 26), self.devicePixelRatioF()))
        self.wordmark.setText(f'<span style="color:{colors["accent"]}">Mol</span>Studio')
        self.theme_button.setText("Koyu tema" if self.config.theme == "light" else "Açık tema")

    def _set_theme(self, mode: str):
        self.config.theme = mode
        self.config.save()
        app = QApplication.instance()
        if app:
            theme.apply_theme(app, mode)
        for m in ("dark", "light"):
            act = getattr(self, f"_act_theme_{m}", None)
            if act:
                act.setChecked(m == mode)
        self.job_panel.set_theme(mode)
        self._update_brand_and_theme()

    # ------------------------------------------------ docking sekmesi ----
    def _build_docking_tab(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        self.btn_validate = QPushButton("Yolu Doğrula")
        self.btn_run = QPushButton("Docking Başlat")
        self.btn_stop = QPushButton("Durdur")
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(False)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Hazır")
        self.progress_bar.setMinimumWidth(200)
        self.progress_bar.setMaximumWidth(420)
        self.elapsed_label = QLabel("Süre: 0 sn")
        self.elapsed_label.setObjectName("hint")
        self.elapsed_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.elapsed_timer = QTimer(self)
        self.elapsed_timer.setInterval(1000)
        self.elapsed_timer.timeout.connect(self.update_elapsed_label)
        self._run_start_time: float | None = None

        control = QWidget()
        control.setObjectName("commandBar")
        control.setAttribute(Qt.WA_StyledBackground)
        cl = QHBoxLayout(control)
        cl.setContentsMargins(10, 5, 10, 5)
        cl.setSpacing(16)
        btns = QHBoxLayout()
        btns.setContentsMargins(0, 0, 0, 0)
        btns.setSpacing(8)
        self.btn_install = QPushButton("Vina-ACO kur")
        self.btn_install.setToolTip(
            "Vina-ACO'yu klonlayıp derler (CMake + Boost gerekir). "
            "Kuyruğa bir iş olarak girer; ilerlemesi İşler sekmesinde."
        )
        btns.addWidget(self.btn_validate)
        btns.addWidget(self.btn_run)
        btns.addWidget(self.btn_stop)
        btns.addWidget(self.btn_install)

        status = QVBoxLayout()
        status.setContentsMargins(0, 0, 0, 0)
        status.setSpacing(3)
        status.addWidget(self.progress_bar)
        status.addWidget(self.elapsed_label)

        cl.addLayout(btns)
        cl.addStretch()
        cl.addLayout(status)
        control.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        root.addWidget(control)

        content_split = QSplitter(Qt.Vertical)
        content_split.setChildrenCollapsible(False)
        content_split.setHandleWidth(6)

        # Parametre formu pencereden uzun olabiliyor. Eskiden doğrudan
        # ayırıcıya konuyordu ve alan yetmediğinde satırlar kaydırılmak
        # yerine kırpılıyordu (alt satırlar yarım görünüyordu). Kaydırma
        # alanı bunu çözüyor.
        param_scroll = _scrollable(self.param_panel)
        param_scroll.setMinimumHeight(140)
        # Formun kendi doğal yüksekliğinden fazlasını almasın: yoksa geniş
        # bir pencerede üstte boşluk durup sonuç tablosu dar kalıyor.
        # Alan yetmediğinde küçülüp kaydırmaya geçiyor.
        self._param_scroll = param_scroll
        content_split.addWidget(param_scroll)

        panels_split = QSplitter(Qt.Horizontal)
        panels_split.setChildrenCollapsible(False)
        panels_split.setHandleWidth(6)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        lv.addWidget(self.result_panel, 1)

        # Sonuçları sonraki aşamalara aktarma: pozun kalitesi MM-GBSA ve
        # MD'nin tamamını belirlediği için aktarım elle ve açık yapılıyor.
        self.btn_to_gbsa = QPushButton("İlk 10 pozu MM-GBSA'ya gönder")
        self.btn_to_md = QPushButton("Seçili pozu MD'ye gönder")
        self.btn_to_gbsa.setEnabled(False)
        self.btn_to_md.setEnabled(False)
        lv.addWidget(self.btn_to_gbsa)
        lv.addWidget(self.btn_to_md)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(3000)
        self.log_view.setObjectName("log")
        self.log_view.setPlaceholderText("Çalışma günlüğü burada görünecek.")
        self.log_view.setMinimumHeight(56)
        lv.addWidget(self.log_view, 1)

        self.viewer3d.setMinimumWidth(320)
        self.viewer2d.setMinimumWidth(240)
        left.setMinimumWidth(260)
        panels_split.addWidget(left)
        for title, viewer in (("3D yapı", self.viewer3d), ("2D etkileşimler", self.viewer2d)):
            container = QWidget()
            layout = QVBoxLayout(container)
            layout.setContentsMargins(0, 0, 0, 0)
            heading = QLabel(title)
            heading.setObjectName("viewerTitle")
            layout.addWidget(heading)
            viewport = _scrollable(viewer)
            viewport.setMinimumWidth(viewer.minimumWidth())
            viewport.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            layout.addWidget(viewport, 1)
            panels_split.addWidget(container)
        panels_split.setSizes([520, 760, 380])
        content_split.addWidget(panels_split)
        content_split.setStretchFactor(0, 0)
        content_split.setStretchFactor(1, 1)
        self._content_split = content_split
        # Gerçek yükseklik ancak yerleşim kurulduktan sonra belli oluyor.
        QTimer.singleShot(0, self._fit_param_area)
        root.addWidget(content_split, 1)

        self.btn_run.setObjectName("primary")
        self.btn_stop.setObjectName("danger")
        self.btn_validate.clicked.connect(self.on_validate)
        self.btn_run.clicked.connect(self.on_run)
        self.btn_stop.clicked.connect(self.on_stop)
        self.btn_to_gbsa.clicked.connect(self._send_to_gbsa)
        self.btn_to_md.clicked.connect(self._send_to_md)
        self.btn_install.clicked.connect(self._install_vina_aco)
        return page

    def _install_vina_aco(self):
        """Vina-ACO'yu derleyen bir iş kur. Derleme dakikalar sürüyor."""
        from core.vina_aco import build_setup_script, find_vina_aco

        target = Path.home() / "tools" / "Vina-ACO"
        existing = find_vina_aco()
        question = (
            f"Vina-ACO {target} altına kurulacak ve derlenecek.\n"
            "Gerekli: git, cmake (≥3.16), g++ ve Boost geliştirme paketleri.\n\n"
        )
        if existing:
            question += f"Zaten kurulu bir ikili var:\n{existing}\nYeniden derlensin mi?"
        else:
            question += "Devam edilsin mi?"
        if QMessageBox.question(self, "Vina-ACO kurulumu", question) != QMessageBox.Yes:
            return

        job = self.jobs.create(
            "setup", "Vina-ACO derleme",
            build_setup_script(target),
            params={"target": str(target)},
            outdir=str(target / "bin"),
        )
        job.start()
        self._on_job_created(job.job_id)
        self.tabs.setCurrentIndex(self._jobs_tab_index)

    # ------------------------------------------------------- eylemler ----
    def on_validate(self):
        ok, msg = self.param_panel.validate_all()
        QMessageBox.information(self, "Doğrulama", msg)
        self.btn_run.setEnabled(ok)
        if ok:
            self.result_panel.set_receptor_path(self.config.receptor or "")

    def on_run(self):
        params = self.param_panel.collect()
        if not params:
            QMessageBox.warning(self, "Hata", "Parametreler eksik.")
            return
        self.result_panel.clear()
        self.log_view.clear()
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.btn_to_gbsa.setEnabled(False)
        self.btn_to_md.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("0%")
        self.result_panel.set_receptor_path(params["receptor"])
        self._run_start_time = time.monotonic()
        self.update_elapsed_label()
        self.elapsed_timer.start()
        self.runner.start_run(params)

    def on_stop(self):
        if self.runner.is_running():
            self.runner.cancel()
            self.btn_stop.setEnabled(False)
            self.statusBar().showMessage("Durduruluyor…")

    def on_result_row(self, ligand_name: str, affinity: float, pose: int, out_path: str):
        self.result_panel.add_result(ligand_name, affinity, pose, out_path)

    def on_log(self, line: str):
        self.log_view.appendPlainText(line)

    def on_finished(self, ok: bool, msg: str):
        total_secs = 0.0
        if self.elapsed_timer.isActive():
            self.elapsed_timer.stop()
        if self._run_start_time is not None:
            total_secs = max(0.0, time.monotonic() - self._run_start_time)
        self._run_start_time = None
        self.elapsed_label.setText(f"Süre: {int(total_secs)} sn" if total_secs else "Süre: 0 sn")
        full = f"{msg}\nToplam süre: {total_secs:.1f} sn" if total_secs else msg
        QMessageBox.information(self, "Bitti", full)
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        has_results = self.result_panel.ligand_count() > 0
        self.btn_to_gbsa.setEnabled(has_results)
        self.btn_to_md.setEnabled(has_results)

    def update_viewers(self, receptor_path, ligand_path):
        self.viewer3d.show_complex(receptor_path, ligand_path)
        self.viewer2d.show_interaction_map(receptor_path, ligand_path)

    def on_progress(self, processed: int, total: int):
        if total <= 0:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(0)
            self.progress_bar.setFormat("0/0 (0%)")
            return
        percent = max(0, min(100, int(round((processed / total) * 100))))
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(percent)
        self.progress_bar.setFormat(f"{processed}/{total} (%p%)")

    def update_elapsed_label(self):
        if self._run_start_time is None:
            self.elapsed_label.setText("Süre: 0 sn")
            return
        elapsed = max(0, int(time.monotonic() - self._run_start_time))
        self.elapsed_label.setText(f"Süre: {elapsed} sn")

    # --------------------------------------------- sonraki aşamalara ----
    def _send_to_gbsa(self):
        poses = self.result_panel.best_poses(top_n=10)
        if not poses:
            QMessageBox.information(self, "MM-GBSA", "Aktarılacak poz yok.")
            return
        self.gbsa_panel.add_poses(poses)
        rec = self.config.receptor or ""
        if rec.lower().endswith(".pdbqt"):
            # MM-GBSA reseptörü PDB ister; PDBQT'yi oraya yazıp kullanıcıyı
            # yanıltmaktansa alanı boş bırakıp nedenini söylüyoruz.
            QMessageBox.information(
                self, "MM-GBSA",
                f"{len(poses)} poz aktarıldı.\n\n"
                "Reseptör alanını doldurmadım: docking reseptörü PDBQT, "
                "tleap ise hidrojenli bir PDB istiyor. MM-GBSA sekmesinde "
                "reseptörün PDB halini seçin."
            )
        else:
            self.gbsa_panel.ed_rec.setText(rec)
            QMessageBox.information(self, "MM-GBSA", f"{len(poses)} poz aktarıldı.")
        self.tabs.setCurrentIndex(2)

    def _send_to_md(self):
        cur = self.result_panel.current_pose()
        if not cur:
            QMessageBox.information(
                self, "MD", "Önce sonuç tablosundan bir ligand seçin."
            )
            return
        ligand, path = cur
        self.md_panel.set_ligand(path)
        rec = self.config.receptor or ""
        if rec and not rec.lower().endswith(".pdbqt"):
            self.md_panel.ed_rec.setText(rec)
        self.tabs.setCurrentIndex(3)
        self.statusBar().showMessage(f"MD'ye aktarıldı: {ligand}", 5000)

    def _use_af3_structure(self, cif_path: str):
        """
        AF3 yapısını sonraki aşamalara aktar.

        AF3 mmCIF yazıyor; docking PDBQT, MD ve MM-GBSA ise PDB istiyor.
        Dönüştürme burada yapılmıyor: hangi zincirin, hangi iyonun ve hangi
        protonasyonun kalacağı hedefe göre değişiyor ve sessizce karar
        vermek yanlış bir reseptör üretir.
        """
        self.md_panel.ed_rec.setText(cif_path)
        self.gbsa_panel.ed_rec.setText(cif_path)
        QMessageBox.information(
            self, "AlphaFold3",
            f"Seçilen yapı panellere yazıldı:\n{cif_path}\n\n"
            "Bu bir mmCIF. Docking için PDBQT'ye, MD/MM-GBSA için hidrojenli "
            "PDB'ye çevirmeniz gerekiyor; hangi zincirin ve iyonların "
            "kalacağına otomatik karar vermiyorum."
        )

    # ------------------------------------------------------- kuyruk ----
    def _on_job_created(self, job_id: str):
        self.job_panel.select_job(job_id)
        self.statusBar().showMessage("İş kuyruğa alındı ve başlatıldı.", 5000)

    def _on_job_finished(self, job_id: str, ok: bool):
        job = self.jobs.get(job_id)
        if not job:
            return
        if job.kind == "setup" and ok:
            from core.vina_aco import find_vina_aco
            found = find_vina_aco()
            if found:
                self.param_panel.ed_bin.setText(found)
                self.config.vina_bin = found
                self.config.save()
        if job.kind == "mmgbsa" and ok:
            self.gbsa_panel.show_results(str(Path(job.dir) / "GBSA.dat"))
        elif job.kind == "af3" and ok and job.outdir:
            self.af3_panel.show_results(job.outdir)
        state = "bitti" if ok else "başarısız"
        self.statusBar().showMessage(f"{job.label}: {state}", 10000)

    def _refresh_job_tab_title(self):
        n = self.jobs.running_count()
        self.tabs.setTabText(self._jobs_tab_index, f"İşler ({n})" if n else "İşler")

    def closeEvent(self, event):
        """
        Kapanırken koşan işleri öldürmüyoruz.

        Kuyruktaki işler ayrı oturumlarda koşuyor; arayüzü kapatmak onları
        durdurmaz ve durdurmamalı. Kullanıcıya yalnızca ne olduğunu söylüyoruz.
        """
        n = self.jobs.running_count()
        if n:
            QMessageBox.information(
                self, "Koşan işler",
                f"{n} iş arka planda koşmaya devam edecek.\n"
                "Durdurmak isterseniz İşler sekmesinden iptal edin."
            )
        if self.runner.is_running():
            self.runner.cancel()
        event.accept()


def _scrollable(widget: QWidget) -> QScrollArea:
    """
    Bir paneli dikey kaydırma alanına sar.

    setWidgetResizable(True) olmadan panel kendi sizeHint'inde kalıp
    yatayda kırpılıyor; yatay çubuğu kapatmak da gerekiyor, yoksa uzun
    bir dosya yolu bütün formu yatay kaydırmaya zorluyor.
    """
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setFrameShape(QScrollArea.NoFrame)
    area.setWidget(widget)
    return area
