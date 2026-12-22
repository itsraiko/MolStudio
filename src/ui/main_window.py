"""
Ana pencere: Docking | AlphaFold3 | MM-GBSA | MD | İşler.

Docking sekmesi eskisi gibi arayüz içinde, bir QThread'de koşuyor; tarama
dakikalar sürüyor ve kullanıcı sonucu burada görmek istiyor.

AF3, MM-GBSA ve MD ise kuyruğa iş atıyor: bunlar saatler, bazen günler süren
işler ve arayüzün ömrüne bağlı olmamaları gerekiyor. Üç panel de hesabı
kendisi yapmaz, bir run.sh üretip ayrı bir oturumda başlatır (bkz. core/jobs.py).
"""
from ui.preferences import t
from html import escape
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
from core.tools import cancel_checks
from ui.widgets.af3_panel import AF3Panel
from ui.widgets.job_panel import JobPanel
from ui.widgets.md_panel import MDPanel
from ui.widgets.mmgbsa_panel import MMGBSAPanel
from ui.widgets.param_panel import ParamPanel
from ui.widgets.prepare_panel import PreparePanel

# Sekme sirasi tek yerde. Kenar cubugu ve "Isler sekmesine gec" cagrilari
# eskiden sabit sayi (4, 5...) kullaniyordu; araya bir sekme eklemek
# hepsini sessizce kaydiriyordu. Artik ad uzerinden.
TAB_ORDER = ["prepare", "docking", "af3", "gbsa", "md", "jobs",
             "home", "projects", "charts"]
TAB = {name: i for i, name in enumerate(TAB_ORDER)}
from ui.widgets.result_panel import ResultPanel
from ui.widgets.viewer_2d import Viewer2D
from ui.widgets.env_banner import EnvBanner, start_env_check
from ui.widgets.viewer_3d import Viewer3D
from ui import theme
from ui.preferences import preferences, notify
from ui.workspace import Projects, Dashboard, Charts, button, label


APP_NAME = "MolStudio"
REPOSITORY = "https://github.com/itsraiko/MolStudio"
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


# Kapanirken ortam denetimini bekleme sureleri (ms).
CLOSE_GRACE_MS = 2000        # bu kadar nazikce bekle, sonra iptal et
CLOSE_CANCEL_WAIT_MS = 1500  # iptalden sonra is parcacigina taninan sure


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
        self.tabs.tabBar().hide()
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
        self.brand = brand
        brand.setObjectName("brandBox")
        self.theme_button = QPushButton()
        self.theme_button.setObjectName("themeSwitch")
        self.theme_button.clicked.connect(self._toggle_theme)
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
        self.sidebar = QWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setAttribute(Qt.WA_StyledBackground)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(9, 15, 9, 10)
        side.setSpacing(5)
        side.addWidget(brand)
        side.addSpacing(14)
        self.nav = {}
        self.groups = []
        for group, entries in [
            (t("ÇALIŞMA ALANI"), [(TAB["home"], "⌂", t("Ana sayfa")),
                                 (TAB["projects"], "▤", t("Projelerim"))]),
            (t("MODELLEME"), [(TAB["prepare"], "⚗", t("Hazırlık")),
                              (TAB["af3"], "∿", "AlphaFold3"),
                              (TAB["docking"], "◎", "Docking"),
                              (TAB["gbsa"], "◇", "MM-GBSA"),
                              (TAB["md"], "↝", "MD")]),
            (t("ANALİZ VE SİSTEM"), [(TAB["charts"], "▥", t("Grafikler")),
                                     (TAB["jobs"], "☷", t("İşler"))]),
        ]:
            heading = label(group, "group")
            side.addWidget(heading)
            self.groups.append(heading)
            for index, symbol, text in entries:
                action = button("", lambda _, i=index: self.tabs.setCurrentIndex(i), "nav")
                action.setCheckable(True)
                action.setAutoExclusive(True)
                action.setToolTip(text)
                action.setAccessibleName(text)
                self.nav[index] = (action, symbol, text)
                side.addWidget(action)
        side.addStretch()
        side.addWidget(self.theme_button)
        self.collapse = button(t("‹  Daralt"), self._toggle_sidebar)
        side.addWidget(self.collapse)
        self.compact = False
        shell = QWidget()
        layout = QHBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.sidebar)
        layout.addWidget(central, 1)
        self.setCentralWidget(shell)

        # ---- paneller ----
        self.param_panel = ParamPanel(self.config)
        self.param_panel.open_setup.connect(self._open_setup)
        self.result_panel = ResultPanel()
        self.viewer3d = Viewer3D()
        self.viewer2d = Viewer2D()
        self.job_panel = JobPanel(self.jobs, self.config.theme)
        self.af3_panel = AF3Panel(self.config, self.jobs)
        self.gbsa_panel = MMGBSAPanel(self.config, self.jobs)
        self.md_panel = MDPanel(self.config, self.jobs)

        self.prepare_panel = PreparePanel(self.config, self.jobs)
        self.tabs.addTab(_scrollable(self.prepare_panel), t("Hazırlık"))
        self.tabs.addTab(self._build_docking_tab(), "Docking")
        # AF3 ve MD panelleri uzun formlar: pencere kısaldığında satırlar
        # kırpılmasın diye kaydırma alanına konuyor. İş kuyruğu ve docking
        # kendi içinde zaten esniyor, onlar sarılmıyor.
        self.tabs.addTab(_scrollable(self.af3_panel), "AlphaFold3")
        self.tabs.addTab(_scrollable(self.gbsa_panel), "MM-GBSA")
        self.tabs.addTab(_scrollable(self.md_panel), "MD")
        self.tabs.addTab(self.job_panel, t("İşler"))
        self._jobs_tab_index = TAB["jobs"]
        self.projects = Projects()
        self.dashboard = Dashboard(self)
        self.tabs.addTab(_scrollable(self.dashboard), t("Ana sayfa"))
        self.tabs.addTab(self.projects, t("Projelerim"))
        self.tabs.addTab(Charts(), t("Grafikler"))
        # Hazırlık -> Docking: hazırlanan dosyalar elle taşınmasın.
        self.prepare_panel.job_created.connect(self._on_job_created)
        self.prepare_panel.receptor_ready.connect(self._on_receptor_ready)
        self.prepare_panel.ligands_ready.connect(self._on_ligands_ready)

        self.tabs.currentChanged.connect(self._navigate)
        self.tabs.setCurrentIndex(TAB["home"])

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
        preferences(self)
        self.result_panel.set_receptor_path(self.config.receptor or "")
        self.statusBar().showMessage(t("Ortam denetleniyor…"))

        # Denetim ~3 saniye suruyor (her arac icin bir alt surec); pencere
        # bunu beklemiyor. İş parçacığına referans tutuluyor, yoksa cop
        # toplayici onu kosarken yok ediyor.
        self._start_check()
        self._job_title_timer = QTimer(self)
        self._job_title_timer.setInterval(2000)
        self._job_title_timer.timeout.connect(self._refresh_job_tab_title)
        self._job_title_timer.start()

    def _navigate(self, index):
        self.nav[index][0].setChecked(True)
        if index == 5:
            self._refresh_job_tab_title()
        elif index == 0 and not getattr(self, "_dock_shown", False):
            self._dock_shown = True
            QTimer.singleShot(0, self._fit_param_area)

    def _toggle_sidebar(self):
        self.compact = not self.compact
        self._layout_sidebar()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "nav"):
            self._layout_sidebar()

    def _layout_sidebar(self):
        small = self.compact or self.width() < 1090
        self.sidebar.setFixedWidth(68 if small else 194)
        self.brand.layout().setContentsMargins(10, 0, 8, 0)
        self.brand_icon.setFixedWidth(26)
        self.wordmark.setVisible(not small)
        for heading in self.groups:
            heading.setVisible(not small and self.height() >= 675)
        self.collapse.setVisible(self.width() >= 1090)
        self.collapse.setText("›" if small else t("‹  Daralt"))
        self.theme_button.setVisible(not small)
        for order, (index, (action, symbol, text)) in enumerate(self.nav.items(), 1):
            name = (self.tabs.tabText(index)
                    if index == TAB["jobs"] else text)
            caption = symbol if small else f"{symbol}    {name}"
            if action.text() != caption:
                action.setText(caption)
                action.setShortcut(f"Alt+{order}")
                action.setToolTip(f"{name}  (Alt+{order})")

    def _fit_param_area(self):
        want = self.param_panel.sizeHint().height() + 14
        avail = max(240, self._content_split.height())
        top = min(want, int(avail * 0.55))
        self._param_scroll.setMaximumHeight(want)
        self._content_split.setSizes([top, max(200, avail - top)])

    def _build_menu(self):
        view = self.menuBar().addMenu(t("Görünüm"))
        for label, mode in ((t("Koyu tema"), "dark"), (t("Açık tema"), "light")):
            act = view.addAction(label)
            act.setCheckable(True)
            act.setChecked(self.config.theme == mode)
            act.triggered.connect(lambda _=False, m=mode: self._set_theme(m))
            setattr(self, f"_act_theme_{mode}", act)

        fullscreen = view.addAction(t("Tam ekran"))
        fullscreen.setShortcut("F11")
        fullscreen.triggered.connect(lambda: self.showNormal() if self.isFullScreen() else self.showFullScreen())
        about = self.menuBar().addAction(t("Hakkında"))
        about.triggered.connect(self._show_about)

        tools = self.menuBar().addMenu(t("Araçlar"))
        act_setup = tools.addAction(t("Kurulum ve ortam…"))
        act_setup.setShortcut("Ctrl+K")
        act_setup.triggered.connect(self._open_setup)
        act_recheck = tools.addAction(t("Ortamı yeniden denetle"))
        act_recheck.triggered.connect(self._recheck_env)

    def _show_about(self):
        dialog = QMessageBox(self)
        dialog.setWindowTitle(f"{APP_NAME} · {t('Hakkında')}")
        dialog.setIconPixmap(self.windowIcon().pixmap(56, 56))
        dialog.setTextFormat(Qt.RichText)
        dialog.setTextInteractionFlags(Qt.TextBrowserInteraction)
        license_file = Path(__file__).resolve().parents[2] / "LICENSE"
        try:
            license_text = license_file.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            license_text = ""
        summary = ""
        if license_text:
            license_name = license_text.splitlines()[0]
            dialog.setDetailedText(license_text)
            summary = (
                f"<p>{t('Ticari olmayan kullanım ücretsizdir. Paylaşılan çalışmalarda atıf zorunludur.')}</p>"
                f"<p>{t('Ticari kullanımdan önce Alican’dan yazılı izin alın.')}<br>"
                '<a href="https://github.com/itsraiko/MolStudio/issues">https://github.com/itsraiko/MolStudio/issues</a></p>'
            )
        else:
            license_name = t("Belirtilmemiş")
        dialog.setText(
            f"<h2>{APP_NAME}</h2>{TAGLINE}<br>© 2026 Alican<br><br>"
            f'<b>GitHub</b> &nbsp; <a href="{REPOSITORY}">itsraiko/MolStudio</a><br>'
            f"<b>{t('Lisans')}</b> &nbsp; {escape(license_name)}{summary}"
        )
        dialog.exec()
        dialog.deleteLater()

    def _on_env_checked(self, checks):
        """Denetim bitti: bandi guncelle, durum cubuguna ozet yaz."""
        from core.preflight import missing

        if not checks:
            return          # iptal edilmis denetim; eldeki rapor dursun
        self._env_checks = checks
        miss = missing(checks)
        self.env_banner.show_report(checks)
        self.dashboard.env.setText(str(len(miss)) + " " + t("araç eksik") if miss else t("Ortam hazır"))
        if miss:
            self.statusBar().showMessage(
                f"{len(miss)} {t('araç eksik')}: " + ", ".join(c.name for c in miss)
            )
        else:
            self.statusBar().showMessage(
                t("Ortam tamam ({} araç)").format(len(checks)), 8000
            )

    def _recheck_env(self):
        """Kurulumdan sonra elle yeniden denetim."""
        if self._env_thread.isRunning():
            return
        self.statusBar().showMessage(t("Ortam denetleniyor…"))
        self._start_check()

    def _start_check(self):
        self.dashboard.env.setText(t("Ortam denetleniyor…"))
        self._env_thread, self._env_worker = start_env_check(self, self.config, self._on_env_checked)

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
        if hasattr(self, "tray"):
            self.tray.setIcon(icon)
        self.brand_icon.setPixmap(icon.pixmap(QSize(26, 26), self.devicePixelRatioF()))
        self.wordmark.setText(f'<span style="color:{colors["accent"]}">Mol</span>Studio')
        self.theme_button.setText(t("Koyu tema") if self.config.theme == "light" else t("Açık tema"))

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
        self.viewer3d.set_theme(mode)   # sahneyi kurmadan arka plani degistir
        self._update_brand_and_theme()

    # ------------------------------------------------ docking sekmesi ----
    def _build_docking_tab(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        self.btn_validate = QPushButton(t("Yolu Doğrula"))
        self.btn_run = QPushButton(t("Docking Başlat"))
        self.btn_stop = QPushButton(t("Durdur"))
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(False)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat(t("Hazır"))
        self.progress_bar.setMinimumWidth(200)
        self.progress_bar.setMaximumWidth(420)
        self.elapsed_label = QLabel(t("Süre: 0 sn"))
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
        self.btn_install = QPushButton()
        # Etiket seçili motora göre; sabit "Vina-ACO kur" yazmak,
        # QuickVina seçiliyken yanlış motoru kurdurur.
        self.param_panel.cmb_engine.currentIndexChanged.connect(
            self._sync_install_button)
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
        self.btn_to_gbsa = QPushButton(t("İlk 10 pozu MM-GBSA'ya gönder"))
        self.btn_to_md = QPushButton(t("Seçili pozu MD'ye gönder"))
        self.btn_to_gbsa.setEnabled(False)
        self.btn_to_md.setEnabled(False)
        lv.addWidget(self.btn_to_gbsa)
        lv.addWidget(self.btn_to_md)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(3000)
        self.log_view.setObjectName("log")
        self.log_view.setPlaceholderText(t("Çalışma günlüğü burada görünecek."))
        self.log_view.setMinimumHeight(56)
        lv.addWidget(self.log_view, 1)

        self.viewer3d.setMinimumWidth(320)
        self.viewer2d.setMinimumWidth(240)
        left.setMinimumWidth(260)
        panels_split.addWidget(left)
        for title, viewer in ((t("3D yapı"), self.viewer3d), (t("2D etkileşimler"), self.viewer2d)):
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
        root.addWidget(content_split, 1)

        self.btn_run.setObjectName("primary")
        self.btn_stop.setObjectName("danger")
        self.btn_validate.clicked.connect(self.on_validate)
        self.btn_run.clicked.connect(self.on_run)
        self.btn_stop.clicked.connect(self.on_stop)
        self.btn_to_gbsa.clicked.connect(self._send_to_gbsa)
        self.btn_to_md.clicked.connect(self._send_to_md)
        self.btn_install.clicked.connect(self._install_engine)
        self._sync_install_button()
        return page

    def _sync_install_button(self):
        from core.engines import ENGINES
        key = self.param_panel.cmb_engine.currentData() or "vina_aco"
        name = ENGINES[key].name if key in ENGINES else key
        self.btn_install.setText(t("{} kur").format(name))
        self.btn_install.setToolTip(
            t("{} ikilisini klonlayıp derler. Kuyruğa bir iş olarak "
              "girer; ilerlemesi İşler sekmesinde.").format(name))

    def _install_engine(self):
        """Seçili docking motorunu derleyen bir iş kur. Dakikalar sürer."""
        from core.engines import (
            ENGINES, build_vina_gpu_script, find_engine,
        )
        from core.vina_aco import build_setup_script

        key = self.param_panel.cmb_engine.currentData() or "vina_aco"
        name = ENGINES[key].name if key in ENGINES else key
        if key == "quickvina_gpu":
            target = Path.home() / "tools" / "Vina-GPU-2.1"
            script = build_vina_gpu_script(target)
            needs = t("Gerekli: git, make, gcc, Boost, OpenCL başlıkları "
                      "ve libOpenCL.")
            outdir = str(target / "QuickVina2-GPU-2.1")
        else:
            target = Path.home() / "tools" / "Vina-ACO"
            script = build_setup_script(target)
            needs = t("Gerekli: git, cmake (≥3.16), g++ ve Boost "
                      "geliştirme paketleri.")
            outdir = str(target / "bin")

        existing = find_engine(key, self.config)
        question = (
            t("{} {} altına kurulacak ve derlenecek.").format(name, target)
            + "\n" + needs + "\n\n"
        )
        if existing:
            question += (t("Zaten kurulu bir ikili var:") + f"\n{existing}\n"
                         + t("Yeniden derlensin mi?"))
        else:
            question += t("Devam edilsin mi?")
        if QMessageBox.question(
            self, t("{} kurulumu").format(name), question,
        ) != QMessageBox.Yes:
            return

        job = self.jobs.create(
            "setup", t("{} derleme").format(name), script,
            params={"target": str(target), "engine": key},
            outdir=outdir,
        )
        job.start()
        self._on_job_created(job.job_id)
        self.tabs.setCurrentIndex(self._jobs_tab_index)

    # ------------------------------------------------------- eylemler ----
    def on_validate(self):
        ok, msg = self.param_panel.validate_all()
        QMessageBox.information(self, t("Doğrulama"), msg)
        self.btn_run.setEnabled(ok)
        if ok:
            self.result_panel.set_receptor_path(self.config.receptor or "")

    def on_run(self):
        params = self.param_panel.collect()
        if not params:
            QMessageBox.warning(self, t("Hata"), t("Parametreler eksik."))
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
            self.statusBar().showMessage(t("Durduruluyor…"))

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
        self.elapsed_label.setText(t("Süre: {} sn").format(int(total_secs)) if total_secs else t("Süre: 0 sn"))
        full = (f"{msg}\n" + t("Toplam süre: {} sn").format(f"{total_secs:.1f}")
                if total_secs else msg)
        notify(self, "Docking", ok)
        QMessageBox.information(self, t("Bitti"), full)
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
            self.elapsed_label.setText(t("Süre: 0 sn"))
            return
        elapsed = max(0, int(time.monotonic() - self._run_start_time))
        self.elapsed_label.setText(t("Süre: {} sn").format(elapsed))

    # --------------------------------------------- sonraki aşamalara ----
    def _send_to_gbsa(self):
        poses = self.result_panel.best_poses(top_n=10)
        if not poses:
            QMessageBox.information(self, "MM-GBSA", t("Aktarılacak poz yok."))
            return
        self.gbsa_panel.add_poses(poses)
        rec = self.config.receptor or ""
        if rec.lower().endswith(".pdbqt"):
            # MM-GBSA reseptörü PDB ister; PDBQT'yi oraya yazıp kullanıcıyı
            # yanıltmaktansa alanı boş bırakıp nedenini söylüyoruz.
            QMessageBox.information(
                self, "MM-GBSA",
                t("{} poz aktarıldı.").format(len(poses)) + "\n\n"
                + t("Reseptör alanını doldurmadım: docking reseptörü PDBQT, "
                    "tleap ise hidrojenli bir PDB istiyor. MM-GBSA sekmesinde "
                    "reseptörün PDB halini seçin.")
            )
        else:
            self.gbsa_panel.ed_rec.setText(rec)
            QMessageBox.information(self, "MM-GBSA",
                                    t("{} poz aktarıldı.").format(len(poses)))
        self.tabs.setCurrentIndex(2)

    def _send_to_md(self):
        cur = self.result_panel.current_pose()
        if not cur:
            QMessageBox.information(
                self, "MD", t("Önce sonuç tablosundan bir ligand seçin.")
            )
            return
        ligand, path = cur
        self.md_panel.set_ligand(path)
        rec = self.config.receptor or ""
        if rec and not rec.lower().endswith(".pdbqt"):
            self.md_panel.ed_rec.setText(rec)
        self.tabs.setCurrentIndex(3)
        self.statusBar().showMessage(t("MD'ye aktarıldı") + f": {ligand}", 5000)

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
            t("Seçilen yapı panellere yazıldı:") + f"\n{cif_path}\n\n"
            + t("Bu bir mmCIF. Docking için PDBQT'ye, MD/MM-GBSA için "
                "hidrojenli PDB'ye çevirmeniz gerekiyor; hangi zincirin ve "
                "iyonların kalacağına otomatik karar vermiyorum.")
        )

    # ------------------------------------------------------- kuyruk ----
    def _on_job_created(self, job_id: str):
        self.job_panel.select_job(job_id)
        self.statusBar().showMessage(t("İş kuyruğa alındı ve başlatıldı."), 5000)

    def _on_receptor_ready(self, path: str):
        """
        Hazırlık sekmesi bir reseptör işi başlattı.

        Dosya henüz YOK: iş arka planda koşuyor. Yolu şimdi yazıyoruz
        ki iş bitince Docking sekmesi hazır olsun; doğrulama zaten
        "Doğrula"da ve koşu başında dosyanın varlığına bakıyor.
        """
        self.param_panel.ed_receptor.setText(path)
        self.statusBar().showMessage(
            t("Reseptör hazırlanınca Docking sekmesinde kullanılacak: {}")
            .format(Path(path).name), 8000)

    def _on_ligands_ready(self, path: str):
        self.param_panel.ed_lig_dir.setText(path)
        self.statusBar().showMessage(
            t("Hazırlanan ligandlar Docking sekmesine bağlandı: {}")
            .format(path), 8000)

    def _on_job_finished(self, job_id: str, ok: bool):
        job = self.jobs.get(job_id)
        if not job:
            return
        if job.kind == "setup" and ok:
            # Kurulan sey hangi motorsa onun yolu tazelensin; seçili
            # motorun yolunu başka bir motorunkiyle doldurmuyoruz.
            self.param_panel._sync_engine()
            self.prepare_panel.refresh_tools()
            from core.engines import find_engine
            found = find_engine(self.config.engine, self.config)
            if found:
                if self.config.engine == "quickvina_gpu":
                    self.config.qv_gpu_bin = found
                else:
                    self.config.vina_bin = found
                self.config.save()
        if job.kind == "prep" and ok:
            self.prepare_panel.refresh_tools()
        if job.kind == "mmgbsa" and ok:
            self.gbsa_panel.show_results(str(Path(job.dir) / "GBSA.dat"))
        elif job.kind == "af3" and ok and job.outdir:
            self.af3_panel.show_results(job.outdir)
        notify(self, job.label, ok)

    def _refresh_job_tab_title(self):
        jobs = self.jobs.all()
        n = sum(j.status == "RUNNING" for j in jobs)
        if self.tabs.currentIndex() == 5:
            self.dashboard.refresh(jobs)
        self.tabs.setTabText(self._jobs_tab_index, f"{t('İşler')} ({n})" if n else t("İşler"))

        self._layout_sidebar()

    def _force_close(self):
        """
        Denetim uzadiysa onu iptal edip kapan.

        cancel_checks() kosan alt sureci olduruyor ve kalanlari atlatiyor,
        boylece is parcacigi bir saniye icinde donuyor. Donmezse de
        beklemeye devam ediyoruz: kosan bir QThread'i yok etmektense
        pencerenin acik kalmasi yeglenir, cunku oteki Qt'yi abort ettiriyor.
        """
        if not self._env_thread.isRunning():
            return                      # normal yoldan zaten kapandi
        self.statusBar().showMessage(t("Ortam denetimi iptal ediliyor…"))
        cancel_checks()
        self._env_thread.quit()
        if self._env_thread.wait(CLOSE_CANCEL_WAIT_MS):
            self.close()
        else:
            QTimer.singleShot(CLOSE_GRACE_MS, self._force_close)

    def closeEvent(self, event):
        """
        Kapanırken koşan işleri öldürmüyoruz.

        Kuyruktaki işler ayrı oturumlarda koşuyor; arayüzü kapatmak onları
        durdurmaz ve durdurmamalı. Kullanıcıya yalnızca ne olduğunu söylüyoruz.
        """
        if self.projects.worker.state() != self.projects.worker.ProcessState.NotRunning:
            event.ignore()
            self.statusBar().showMessage(t("Arşiv işlemi sürüyor…"))
            return
        n = self.jobs.running_count()
        if self._env_thread.isRunning():
            # Denetim bitene kadar kapanmayi erteliyoruz: QThread pencerenin
            # cocugu, kosarken yok edilirse Qt abort ediyor. Ama sinirsiz
            # beklemiyoruz; takilmis bir arac pencereyi rehin alamasin diye
            # once nazikce bekleyip sonra denetimi iptal ediyoruz.
            event.ignore()
            self.statusBar().showMessage(t("Ortam denetimi bittiğinde kapanacak…"))
            self._env_thread.finished.connect(self.close, Qt.UniqueConnection)
            QTimer.singleShot(CLOSE_GRACE_MS, self._force_close)
            if not self._env_thread.isRunning():
                QTimer.singleShot(0, self.close)
            return
        self.dashboard.gpu.kill()
        self.dashboard.gpu.waitForFinished(500)
        if n:
            QMessageBox.information(
                self, t("Koşan işler"),
                t("{} iş arka planda koşmaya devam edecek.").format(n) + "\n"
                + t("Durdurmak isterseniz İşler sekmesinden iptal edin.")
            )
        if self.runner.is_running():
            self.runner.cancel()
        self.tray.hide()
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
