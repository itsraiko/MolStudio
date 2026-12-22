"""Application preferences, desktop notifications and startup artwork."""
from shutil import which
from PySide6.QtCore import QProcess, QSettings, Qt, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QActionGroup, QColor, QPainter, QFont
from PySide6.QtWidgets import QWidget, QSystemTrayIcon

from ui import theme

settings = QSettings("MolStudio", "Interface")
english = settings.value("language", "tr") == "en"


def t(text):
    return EN.get(text, text) if english else text


def preferences(window):
    menu = window.menuBar().addMenu(t("Tercihler"))
    language = menu.addMenu(t("Dil (yeniden başlatınca)"))
    group = QActionGroup(language)
    for code, caption in (("tr", "Türkçe"), ("en", "English")):
        action = language.addAction(caption)
        action.setCheckable(True)
        action.setChecked(code == settings.value("language", "tr"))
        group.addAction(action)
        action.triggered.connect(lambda _, key=code: settings.setValue("language", key))
    for key, caption in (("notify", "Masaüstü bildirimleri"), ("splash", "Açılış animasyonu")):
        action = menu.addAction(t(caption))
        action.setCheckable(True)
        action.setChecked(settings.value(key, True, type=bool))
        action.toggled.connect(lambda enabled, k=key: settings.setValue(k, enabled))
    tray = QSystemTrayIcon(window.windowIcon(), window)
    tray.setToolTip("MolStudio")

    def focus():
        window.showNormal()
        window.raise_()
        window.activateWindow()

    tray.activated.connect(lambda reason: focus() if reason == QSystemTrayIcon.Trigger else None)
    tray.messageClicked.connect(focus)
    window.tray = tray


def notify(window, name, ok):
    message = name + " · " + t("Tamamlandı" if ok else "Başarısız")
    window.statusBar().showMessage(message, 10000)
    if not settings.value("notify", True, type=bool):
        return
    tray = window.tray
    if tray.isSystemTrayAvailable() and tray.supportsMessages():
        tray.show()
        tray.showMessage("MolStudio", message, tray.Information if ok else tray.Warning, 6000)
    else:
        sender = which("notify-send")
        if sender and QProcess.startDetached(sender, ["--app-name=MolStudio", "--", "MolStudio", message])[0]:
            return
        from PySide6.QtWidgets import QApplication
        QApplication.alert(window, 5000)


class Intro(QWidget):
    def __init__(self, window):
        super().__init__(window, Qt.SplashScreen | Qt.FramelessWindowHint)
        self.window_ref = window
        self.setFixedSize(460, 196)
        self.move(window.screen().availableGeometry().center() - self.rect().center())
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(850)
        self.animation.setStartValue(0.)
        self.animation.setEndValue(1.)
        self.animation.setEasingCurve(QEasingCurve.OutCubic)
        self.animation.valueChanged.connect(self.update_frame)
        self.animation.finished.connect(self.finish)
        self.progress = 0.
        self.show()
        self.animation.start()

    def update_frame(self, value):
        self.progress = value
        self.update()

    def mousePressEvent(self, event):
        self.finish()

    def finish(self):
        self.animation.stop()
        self.window_ref.show()
        self.hide()
        self.deleteLater()

    def paintEvent(self, event):
        colors = theme.THEMES[self.window_ref.config.theme]
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.fillRect(self.rect(), QColor(colors["bg"]))
            painter.save()
            painter.translate(92, 94)
            painter.rotate(-50 * (1 - self.progress))
            self.window_ref.windowIcon().paint(painter, -37, -37, 74, 74)
            painter.restore()
            painter.setPen(QColor(colors["text"]))
            painter.setFont(QFont("Sans Serif", 27, QFont.Bold))
            painter.drawText(148, 95, "MolStudio")
            painter.setFont(QFont("Sans Serif", 10))
            painter.setPen(QColor(colors["text_dim"]))
            painter.drawText(150, 122, "Integrated Molecular Modeling Suite")
            painter.fillRect(0, 192, int(460 * self.progress), 4, QColor(colors["accent"]))


EN = {'Tercihler': 'Preferences',
 'Dil (yeniden başlatınca)': 'Language (after restart)',
 'Masaüstü bildirimleri': 'Desktop notifications',
 'Açılış animasyonu': 'Startup animation',
 'ÇALIŞMA ALANI': 'WORKSPACE',
 'Ana sayfa': 'Home',
 'Projelerim': 'Projects',
 'MODELLEME': 'MODELING',
 'ANALİZ VE SİSTEM': 'ANALYSIS & SYSTEM',
 'Grafikler': 'Charts',
 'İşler': 'Jobs',
 '‹  Daralt': '‹  Collapse',
 'Görünüm': 'View',
 'Koyu tema': 'Dark theme',
 'Açık tema': 'Light theme',
 'Tam ekran': 'Full screen',
 'Hakkında': 'About',
 'Araçlar': 'Tools',
 'Kurulum ve ortam…': 'Setup and environment…',
 'Kurulum ve ortam': 'Setup and environment',
 'Ortamı yeniden denetle': 'Check environment again',
 'Ortam denetleniyor…': 'Checking environment…',
 'Ortam hazır': 'Environment ready',
 'araç eksik': 'missing tools',
 'Genel bakış': 'Overview',
 '+  Yeni proje': '+  New project',
 'Çalışan': 'Running',
 'Bekleyen': 'Queued',
 'Tamamlanan': 'Completed',
 'Başarısız': 'Failed',
 'Son işler': 'Recent jobs',
 'İş kuyruğunu aç': 'Open job queue',
 'Sistem kullanımı': 'System usage',
 'Son projeler': 'Recent projects',
 'Çalışıyor': 'Running',
 'Tamamlandı': 'Completed',
 'Hata': 'Error',
 'Bekliyor': 'Queued',
 'İptal': 'Canceled',
 'Henüz kayıtlı iş yok.': 'No jobs yet.',
 'Bir klasör eklemek için Yeni proje’yi seçin.': 'Select New project to add a '
                                                 'folder.',
 'Klasörler ve notlar bu bilgisayarda saklanır. Hesaplama yolları değişmez.': 'Folders '
                                                                              'and '
                                                                              'notes '
                                                                              'are '
                                                                              'saved '
                                                                              'locally. '
                                                                              'Calculation '
                                                                              'paths '
                                                                              'stay '
                                                                              'unchanged.',
 'Klasör ekle veya oluştur': 'Add or create folder',
 'Klasörü aç': 'Open folder',
 'PDF raporu': 'PDF report',
 'Proje notları': 'Project notes',
 'Notlarınız otomatik kaydedilir.': 'Notes are saved automatically.',
 'Proje klasörünü seçin veya oluşturun': 'Select or create a project folder',
 'Proje': 'Project',
 'Geçerli bir proje klasörü seçin.': 'Select a valid project folder.',
 'Önce bir klasör seçin.': 'Select a folder first.',
 'Proje raporu': 'Project report',
 'Rapor yazılamadı.': 'Could not write report.',
 'Arşivle': 'Archive',
 'Arşiv aç': 'Restore archive',
 'Arşiv işlemi sürüyor…': 'Archive operation in progress…',
 'Arşiv hatası': 'Archive error',
 'Geri yükleme konumu': 'Restore location',
 'Proje dışında yeni bir ZIP seçin': 'Choose a new ZIP file outside the '
                                     'project',
 'Başlıklı CSV veya TSV dosyalarında ortak sayısal sütunları karşılaştırın.': 'Compare '
                                                                              'shared '
                                                                              'numeric '
                                                                              'columns '
                                                                              'in '
                                                                              'CSV '
                                                                              'or '
                                                                              'TSV '
                                                                              'files '
                                                                              'with '
                                                                              'headers.',
 'Dosyaları seç': 'Select files',
 'Veri seç': 'Select data',
 'Ortak sayısal sütun bulunamadı.': 'No shared numeric columns found.',
 'Satır': 'Row',
 'Yolu Doğrula': 'Validate path',
 'Docking Başlat': 'Start docking',
 'Durdur': 'Stop',
 'Hazır': 'Ready',
 'Süre: 0 sn': 'Time: 0 s',
 'Vina-ACO kur': 'Install Vina-ACO',
 "İlk 10 pozu MM-GBSA'ya gönder": 'Send top 10 poses to MM-GBSA',
 "Seçili pozu MD'ye gönder": 'Send selected pose to MD',
 'Çalışma günlüğü burada görünecek.': 'Run log will appear here.',
 '3D yapı': '3D structure',
 '2D etkileşimler': '2D interactions',
 'Doğrulama': 'Validation',
 'Parametreler eksik.': 'Missing parameters.',
 'Bitti': 'Finished',
 'Girdi': 'Input',
 'Seç…': 'Browse…',
 'AF3 dizini:': 'AF3 directory:',
 'İş adı:': 'Job name:',
 "FASTA'dan yükle…": 'Load FASTA…',
 '0 kalıntı': '0 residues',
 'Sekans:': 'Sequence:',
 'İyonlar (CCD):': 'Ions (CCD):',
 'Koşu': 'Run',
 'MSA kaynağı:': 'MSA source:',
 'a3m dosyası:': 'a3m file:',
 'şablon:': 'templates:',
 'tohum:': 'seeds:',
 'parti:': 'batch:',
 'Ayarlar:': 'Settings:',
 'AF3 kur': 'Install AF3',
 'Kurulumu denetle': 'Verify installation',
 'Ortamı denetle': 'Check environment',
 'AlphaFold3 başlat': 'Start AlphaFold3',
 'Yapılar': 'Structures',
 'Sonuç dizini yükle…': 'Load results folder…',
 'Seçili yapıyı reseptör olarak kullan': 'Use selected structure as receptor',
 'Gizle': 'Hide',
 'İptal et': 'Cancel',
 'Dizini aç': 'Open folder',
 'Bitenleri temizle': 'Clear finished jobs',
 'Tür': 'Type',
 'İş': 'Job',
 'Durum': 'Status',
 'Süre': 'Duration',
 'Ayrıntı': 'Details',
 'Kuyruk boş': 'No jobs',
 'Sistem': 'System',
 'Reseptör (PDB):': 'Receptor (PDB):',
 'Ligand pozu:': 'Ligand pose:',
 'net yük:': 'net charge:',
 'Ligand yükü:': 'Ligand charge:',
 'Ligand residü adı:': 'Ligand residue name:',
 'Kuvvet alanı ve kutu': 'Force field and box',
 'Su modeli:': 'Water model:',
 'kenar:': 'edge:',
 'tuz:': 'salt:',
 'Kutu:': 'Box:',
 'üretim:': 'production:',
 'Süreler:': 'Durations:',
 'OpenMP iş parçacığı:': 'OpenMP threads:',
 'Donanım:': 'Hardware:',
 'acpype kur': 'Install acpype',
 'GROMACS kur': 'Install GROMACS',
 'MD başlat': 'Start MD',
 'AmberTools ortamı:': 'AmberTools environment:',
 'paralel:': 'parallel:',
 'Koşu:': 'Run:',
 'Pozlar': 'Poses',
 'Docking sonuçlarından al': 'Import docking results',
 'Dosya ekle…': 'Add file…',
 'Klasör ekle…': 'Add folder…',
 'Temizle': 'Clear',
 'Poz dosyası': 'Pose file',
 'AmberTools kur': 'Install AmberTools',
 'MM-GBSA başlat': 'Start MM-GBSA',
 '0 poz': '0 poses',
 'Sonuçlar': 'Results',
 'Vina-ACO Yolu:': 'Vina-ACO path:',
 'Reseptör (PDBQT):': 'Receptor (PDBQT):',
 'Ligand Klasörü:': 'Ligand folder:',
 'AutoSite ile Bul': 'Find with AutoSite',
 'Arama:': 'Search:',
 'ACO ön ayarı:': 'ACO preset:',
 'ACO varyantı:': 'ACO variant:',
 'Skorlama:': 'Scoring:',
 'En İyi Affinity': 'Best affinity',
 'Seçili Poz': 'Selected pose',
 'Skora göre sırala (en iyi önce)': 'Sort by score (best first)',
 'Yeniden tara': 'Scan again',
 'Kapat': 'Close',
 '2D Görüntüyü Kaydet': 'Save 2D image',
 'Ligand 2D Görünümü': '2D ligand view',
 '3D Görüntüyü Kaydet': 'Save 3D image',
 'ColabFold MMseqs2 (önerilen)': 'ColabFold MMseqs2 (recommended)',
 'Dosyadan a3m': 'a3m from file',
 "AF3'ün kendi veri hattı": 'AF3 data pipeline',
 'MSA yok (tek sekans)': 'No MSA (single sequence)',
 'yükü dosyadan hesapla': 'calculate charge from file',
 'GPU kullan (-nb/-pme/-bonded gpu)': 'Use GPU (-nb/-pme/-bonded gpu)',
 'yalnızca sistemi hazırla (koşma)': 'prepare system only (no run)',
 'ara dosyaları sakla (hata ayıklama)': 'keep intermediate files (debug)',
 'ACO — karınca kolonisi': 'ACO — ant colony',
 'MC — Vina Monte Carlo (stok davranış)': 'MC — Vina Monte Carlo (standard)',
 'ACO_R — çözüm arşivi (varsayılan)': 'ACO_R — solution archive (default)',
 'MMAS — PLANTS benzeri, karşılaştırma için': 'MMAS — PLANTS-like, for '
                                              'comparison'}


EN.update({
    "Lisans": "License",
    "Ticari olmayan kullanım ücretsizdir. Paylaşılan çalışmalarda atıf zorunludur.":
        "Non-commercial use is free. Attribution is required when sharing work.",
    "Ticari kullanımdan önce Alican’dan yazılı izin alın.":
        "Obtain prior written permission from Alican for commercial use.",
    "Belirtilmemiş": "Not specified",
    "Ortam tamam ({} araç)": "Environment ready ({} tools)",
    "{} iş · {} koşuyor": "{} jobs · {} running",
    "{} kalıntı": "{} residues",
    "{} poz": "{} poses",
    "Süre: {} sn": "Time: {} s",
    "İş kuyruğa alındı ve başlatıldı.": "Job queued and started.",
    "Bu yüzden çalışmayan sekmeler": "Unavailable modules",
    "Ortam denetimi bittiğinde kapanacak…": "Closing after the environment check…",
    'Kur': 'Install',
    'Denetle': 'Verify',
    'Yeniden kur': 'Reinstall',
    'Devam edilsin mi?': 'Continue?',
    'Yine de kurulsun mu?': 'Install anyway?',
    'Yeniden derlensin mi?': 'Rebuild?',
    'Yine de yeni bir sürüm derlensin mi?': 'Build a new version anyway?',
    'Hiçbir şey değiştirilmez.': 'Nothing is modified.',
    'bulunamadı': 'not found',
    'Denetim': 'Check',
    'denetim başarısız': 'check failed',
    'Kaydedildi': 'Saved',
    'Kaydetme Hatası': 'Save Error',
    'Dosya kaydedilemedi.': 'Could not save the file.',
    'Klasör': 'Folder',
    'Sonuç': 'Result',
    'Reseptör': 'Receptor',
    'Reseptör PDB': 'Receptor PDB',
    'PDBQT Reseptör': 'PDBQT Receptor',
    'Ligand Klasörü': 'Ligand Folder',
    'Sekans': 'Sequence',
    'Şablonlar': 'Templates',
    'Tohum': 'Seed',
    'Örnek': 'Sample',
    'çakışma': 'clash',
    'evet': 'yes',
    'hayır': 'no',
    'hazırlık': 'prep only',
    'koloni': 'colonies',
    'poz': 'poses',
    'tohum': 'seed',
    'otomatik': 'auto',
    'rastgele': 'random',
    'ön ayardan': 'from preset',
    'Skor': 'Score',
    'Nokta sayısı': 'Points',
    'Okunamadı': 'Could not read',
    'Bulundu': 'Found',
    'Dizin yok:': 'No such directory:',
    'Kurulumu yapan': 'Installer',
    'Poz Seç': 'Select Pose',
    'Poz dosyaları': 'Pose files',
    'Poz klasörü': 'Pose folder',
    'Koşan işler': 'Running jobs',
    'conda bulunamadı': 'conda not found',
    'MD ortamı': 'MD environment',
    'öğe atlandı': 'item(s) skipped',
    'Ortam denetimi iptal ediliyor…': 'Cancelling the environment check…',
    'PNG Dosyaları (*.png);;JPEG Dosyaları (*.jpg *.jpeg);;Tüm Dosyalar (*)': 'PNG Files (*.png);;JPEG Files (*.jpg *.jpeg);;All Files (*)',
    'run_af3.sh içeren dizin': 'directory containing run_af3.sh',
    'Protein sekansı (tek harf) ya da FASTA yapıştırın…': 'Paste a protein sequence (one-letter) or FASTA…',
    'boş bırakılırsa yalnızca protein katlanır': 'leave empty to fold the protein alone',
    'ZN, MG …  (virgülle ayırın)': 'ZN, MG …  (comma separated)',
    'reseptör PDB': 'receptor PDB',
    'hidrojenli reseptör PDB (PDBQT değil)': 'receptor PDB with hydrogens (not PDBQT)',
    'Bir iş seçin; logu burada akar.': 'Select a job; its log streams here.',
    'AF3 dizini': 'AF3 directory',
    'AF3 sonuç dizini': 'AF3 results directory',
    'Görüntülenecek pozu seçin:': 'Select the pose to display:',
    'Vina-ACO yolu bulunamadı.': 'Vina-ACO path not found.',
    'Reseptör PDBQT bulunamadı.': 'Receptor PDBQT not found.',
    'Ligand klasörü bulunamadı.': 'Ligand folder not found.',
    'Tüm yollar ve parametreler geçerli görünüyor.': 'All paths and parameters look valid.',
    'Geçerli bir reseptör PDB dosyası seçin.': 'Select a valid receptor PDB file.',
    'Geçerli bir ligand pozu seçin.': 'Select a valid ligand pose.',
    'Geçerli bir protein sekansı girin.': 'Enter a valid protein sequence.',
    'Önce geçerli bir reseptör PDBQT dosyası seçin.': 'Select a valid receptor PDBQT file first.',
    'Önce sonuç tablosundan bir ligand seçin.': 'Select a ligand from the results table first.',
    'Bu klasörde .pdbqt yok.': 'No .pdbqt files in this folder.',
    'En az bir poz ekleyin.': 'Add at least one pose.',
    'Aktarılacak poz yok.': 'No poses to send.',
    'a3m dosyası seçilmedi.': 'No a3m file selected.',
    'Bu dizinde AF3 yapısı bulunamadı.': 'No AF3 structure found in this directory.',
    'AF3 bulunamadı.': 'AF3 not found.',
    'AF3 dizini geçersiz.': 'Invalid AF3 directory.',
    'gmx bulunamadı.': 'gmx not found.',
    'AmberTools bulunamadı.': 'AmberTools not found.',
    'antechamber, parmchk2, tleap, sander, ambpdb ve MMPBSA.py gerekli.': 'antechamber, parmchk2, tleap, sander, ambpdb and MMPBSA.py are required.',
    'acpype bulunamadı: ligandın GAFF2 topolojisi onsuz üretilemez.': "acpype not found: the ligand's GAFF2 topology cannot be built without it.",
    'Kurulum: pip install acpype (AmberTools ortamının içine).': 'Install with: pip install acpype (inside the AmberTools environment).',
    "obabel bulunamadı: .pdbqt pozunu .mol2'ye çevirmek için gerekli.": 'obabel not found: needed to convert the .pdbqt pose to .mol2.',
    "obabel bulunamadı: docking pozunu (.pdbqt) antechamber'ın okuyabileceği .mol2'ye çevirmek için gerekli.": 'obabel not found: needed to convert the docking pose (.pdbqt) to the .mol2 that antechamber can read.',
    'pdb2gmx PDBQT okumaz: reseptörü PDB olarak verin.': 'pdb2gmx does not read PDBQT: supply the receptor as a PDB.',
    "PDBQT değil PDB gerekiyor: tleap PDBQT'nin atom tiplerini ve kısmi yüklerini okuyamaz. Reseptörü hidrojenli bir PDB olarak verin.": 'A PDB is required, not a PDBQT: tleap cannot read PDBQT atom types and partial charges. Supply the receptor as a PDB with hydrogens.',
    'Görüntü alınamadı.': 'Could not capture the image.',
    'Kaydedilecek 2D görüntü yok.': 'No 2D image to save.',
    '2D görüntü kaydedildi.': '2D image saved.',
    '3D görüntü kaydedildi.': '3D image saved.',
    'Ligand veya reseptör yüklenemedi.': 'Could not load the ligand or receptor.',
    'Reseptör dosyası bulunamadı.': 'Receptor file not found.',
    'Ligand dosyası bulunamadı.': 'Ligand file not found.',
    'Dosyalar PandaMap için hazırlanamadı.': 'Could not prepare the files for PandaMap.',
    'PandaMap çıktısı yüklenemedi.': 'Could not load the PandaMap output.',
    'PandaMap hatası': 'PandaMap error',
    'PandaMap 2D etkileşim haritası oluşturuluyor…': 'Building the PandaMap 2D interaction map…',
    'PandaMap paketi yüklenmemiş. Lütfen `pip install pandamap` komutunu çalıştırın.': 'The PandaMap package is not installed. Run `pip install pandamap`.',
    'AutoSite çalışıyor...': 'AutoSite running...',
    'AutoSite çalıştırılırken hata oluştu.': 'AutoSite failed to run.',
    'PDB araması yapılamadı ({}).': 'The PDB search failed ({}).',
    'İş şablonsuz devam edecek.': 'The job will continue without templates.',
    '3D görüntüleyici kapalı.': '3D viewer disabled.',
    'QtWebEngine ya da py3Dmol bulunamadı:': 'QtWebEngine or py3Dmol not found:',
    'Kurmak için:': 'To install:',
    'Docking, AlphaFold3, MM-GBSA ve MD bundan etkilenmez.': 'Docking, AlphaFold3, MM-GBSA and MD are unaffected.',
    'durdurulsun mu?': '— stop it?',
    'Koşan süreç ve alt süreçleri sonlandırılır; şimdiye kadar yazılmış dosyalar silinmez.': 'The running process and its children are terminated; files written so far are kept.',
    'Silinecek bitmiş iş yok.': 'No finished jobs to clear.',
    'bitmiş işin kaydı silinsin mi?': 'finished job record(s) — delete them?',
    'Sonuç dizinlerine dokunulmaz, yalnızca kuyruk kaydı ve log silinir.': 'Result directories are untouched; only the queue record and the log are deleted.',
    'iş kaydı silindi.': 'job record(s) deleted.',
    '{} iş arka planda koşmaya devam edecek.': '{} job(s) will keep running in the background.',
    'Durdurmak isterseniz İşler sekmesinden iptal edin.': 'Cancel them from the Jobs tab if you want them stopped.',
    'İş kuyruğa alındı ve başladı.': 'The job is queued and has started.',
    "İlerlemesini İşler sekmesinden izleyebilirsiniz; bitince burada 'Yeniden tara'ya basın.": "Follow it in the Jobs tab; press 'Rescan' here when it finishes.",
    'Kurulum İşler sekmesinde başladı.': 'The installation started in the Jobs tab.',
    "Bitince bu sekmede 'Ortamı denetle'ye basın.": "Press 'Check environment' on this tab when it finishes.",
    "Bitince bu sekmede 'Ortamı denetle'ye basın: yeni kurulum ~/tools altında kendiliğinden bulunur.": "Press 'Check environment' on this tab when it finishes: a new install under ~/tools is picked up automatically.",
    "Bitince 'Kurulumu denetle' ile ağırlıkların yerinde olup olmadığına bakabilirsiniz.": "When it finishes, use 'Verify installation' to check whether the weights are in place.",
    'Derleme İşler sekmesinde başladı; uzun sürer.': 'The build started in the Jobs tab; it takes a while.',
    'Vina-ACO kurulumu': 'Vina-ACO installation',
    'AlphaFold3 kurulumu': 'AlphaFold3 installation',
    'AF3 kurulum denetimi': 'AF3 installation check',
    'AmberTools kurulumu': 'AmberTools installation',
    'acpype kurulumu': 'acpype installation',
    'Vina-ACO {} altına kurulacak ve derlenecek.': 'Vina-ACO will be installed and built under {}.',
    'Vina-ACO {} altına klonlanıp derlenecek.': 'Vina-ACO will be cloned and built under {}.',
    'Gerekli: git, cmake (≥3.16), g++ ve Boost geliştirme paketleri.': 'Required: git, cmake (≥3.16), g++ and the Boost development packages.',
    'Gerekli: git, cmake (≥3.16), g++, Boost.': 'Required: git, cmake (≥3.16), g++, Boost.',
    'Gerekli: CUDA Toolkit (nvcc), cmake, make, g++.': 'Required: CUDA Toolkit (nvcc), cmake, make, g++.',
    'Zaten kurulu bir ikili var:': 'A binary is already installed:',
    'Zaten kurulu bir GROMACS var:': 'GROMACS is already installed:',
    'Zaten kurulu:': 'Already installed:',
    'Zaten çalışan bir acpype var:': 'A working acpype is already present:',
    'Zaten çalışan bir kurulum var:': 'A working installation is already present:',
    'AlphaFold3 kodu şuraya kurulacak:': 'The AlphaFold3 code will be installed to:',
    'AlphaFold3 kodu {} altına kurulacak: depo, venv, jax[cuda12], alphafold3, run_af3.sh.': 'The AlphaFold3 code will be installed under {}: repository, venv, jax[cuda12], alphafold3, run_af3.sh.',
    'Yapılacaklar: depo klonlanır, python 3.11+ ile venv kurulur, jax[cuda12] ve alphafold3 derlenir, run_af3.sh yazılır.': 'What happens: the repository is cloned, a venv is created with python 3.11+, jax[cuda12] and alphafold3 are built, and run_af3.sh is written.',
    'İndirme birkaç GB, derleme uzun sürebilir.': 'The download is several GB and the build can take a long time.',
    'İndirme birkaç GB, derleme uzun sürer.': 'The download is several GB and the build takes a long time.',
    'İndirme birkaç GB, kurulum dakikalar sürebilir.': 'The download is several GB and the install can take minutes.',
    'İndirme birkaç GB.': 'The download is several GB.',
    'YAPILMAYACAK — model ağırlıkları. AF3 parametreleri indirilemiyor; Google bir başvuru formuyla, ayrı bir kullanım şartıyla veriyor:': 'NOT INCLUDED — the model weights. AF3 parameters cannot be downloaded; Google releases them through an application form under separate terms of use:',
    'Model ağırlıkları YAPILMAYACAK — indirilebilir bağlantıları yok:': 'The model weights are NOT installed — there is no downloadable link:',
    'Gelen af3.bin.zst dosyasını models/ içine elle koymanız gerekecek.': 'You will need to place the af3.bin.zst file into models/ yourself.',
    'UYARI: {} boş değil; mevcut kurulum güncellenecek.': 'WARNING: {} is not empty; the existing installation will be updated.',
    '{} denetlenecek.': '{} will be checked.',
    "Bakılacaklar: run_af3.sh içindeki sabit yol, venv, 'import alphafold3', jax'in gördüğü cihazlar, model ağırlıkları ve veri tabanı dizini.": "What is checked: the hard-coded path inside run_af3.sh, the venv, 'import alphafold3', the devices jax sees, the model weights and the database directory.",
    "{} denetlenecek: sabit yollar, venv, 'import alphafold3', jax cihazları, ağırlıklar, veri tabanları.": "{} will be checked: hard-coded paths, the venv, 'import alphafold3', jax devices, weights, databases.",
    "AmberTools conda-forge'dan '{}' ortamına kurulacak.": "AmberTools will be installed from conda-forge into the '{}' environment.",
    "AmberTools conda-forge'dan '{}' ortamına kurulacak (MMPBSA.py dahil).": "AmberTools will be installed from conda-forge into the '{}' environment (MMPBSA.py included).",
    "acpype + openbabel '{}' ortamına kurulacak (AmberTools'u bağımlılık olarak getirir).": "acpype + openbabel will be installed into the '{}' environment (this pulls in AmberTools as a dependency).",
    "acpype + openbabel conda-forge'dan '{}' ortamına kurulacak (AmberTools'u bağımlılık olarak getirir).": "acpype + openbabel will be installed from conda-forge into the '{}' environment (this pulls in AmberTools as a dependency).",
    'GROMACS kaynaktan derlenip {}/gromacs-<sürüm> altına kurulacak (sudo gerekmez).': 'GROMACS will be built from source and installed under {}/gromacs-<version> (no sudo needed).',
    'Derleme donanıma göre 20–60 dakika sürebilir; paralellik boş belleğe göre sınırlanır.': 'The build takes 20–60 minutes depending on the hardware; parallelism is capped by the free memory.',
    'Derleme 20–60 dakika sürebilir; paralellik boş belleğe göre sınırlanır (nproc kadar nvcc bu makinede belleği taşırır).': 'The build takes 20–60 minutes; parallelism is capped by the free memory (one nvcc per core would exhaust memory on this machine).',
    "Not: kuvvet alanları — ff19SB dahil — GROMACS'in kendisiyle gelir, ayrıca kurulmaz.": 'Note: the force fields — ff19SB included — ship with GROMACS itself and are not installed separately.',
    "Not: GROMACS da bulunamadı. Bu tuş GROMACS kurmaz: conda'daki paket CPU derlemesi ve GPU'nuzu kullanmaz. GROMACS'i CUDA ile kendiniz derleyin.": 'Note: GROMACS was not found either. This button does not install it: the conda package is a CPU build and will not use your GPU. Build GROMACS with CUDA yourself.',
    'Bu kurulum conda/mamba ile yapılıyor ama ikisi de bulunamadı.': 'This installation uses conda/mamba, but neither was found.',
    'Miniforge kurduktan sonra tekrar deneyin:': 'Install Miniforge and try again:',
    "Bu kurulum conda/mamba ile yapılıyor ama ikisi de bulunamadı.\n\nPATH'te 'mamba' ya da 'conda' yok ve ~/miniforge3, ~/mambaforge, ~/miniconda3, ~/anaconda3 altında da çıkmadı.\n\nMiniforge kurduktan sonra tekrar deneyin: https://conda-forge.org/download/": "This installation uses conda/mamba, but neither was found.\n\nThere is no 'mamba' or 'conda' on PATH, and none under ~/miniforge3, ~/mambaforge, ~/miniconda3 or ~/anaconda3.\n\nInstall Miniforge and try again: https://conda-forge.org/download/",
    "Önce 'AF3 dizini' alanını doldurun ya da 'AF3 kur' ile kurun.": "Fill in the 'AF3 directory' field first, or install it with 'Install AF3'.",
    'Her kurulum bir iş olarak kuyruğa düşer: arayüzü kapatsanız da sürer, logu İşler sekmesinde kalır. Aynı düğmeler ilgili sekmelerin altında da var.': 'Every installation is queued as a job: it keeps going even if you close the window, and its log stays in the Jobs tab. The same buttons also sit at the bottom of the matching tabs.',
    'Docking motoru. Depoyu klonlar ve derler (C++14, CMake ≥ 3.16, Boost).': 'Docking engine. Clones and builds the repository (C++14, CMake ≥ 3.16, Boost).',
    'Yapı tahmini. Depo + venv + jax[cuda12] + alphafold3 kurar, run_af3.sh yazar.': 'Structure prediction. Installs the repository + venv + jax[cuda12] + alphafold3 and writes run_af3.sh.',
    'Model ağırlıkları kurulamaz: indirilebilir bağlantıları yok, Google başvuru formuyla ve koddan ayrı bir kullanım şartıyla veriyor.': 'The model weights cannot be installed: there is no downloadable link; Google releases them through an application form under terms of use separate from the code.',
    "MM-GBSA'nın tamamı: antechamber, parmchk2, tleap, sander ve MMPBSA.py. Ayrı bir 'MMPBSA kur' yok — MMPBSA.py bu pakette geliyor. Ortam: {}.": "All of MM-GBSA: antechamber, parmchk2, tleap, sander and MMPBSA.py. There is no separate 'Install MMPBSA' — MMPBSA.py ships in this package. Environment: {}.",
    "MM-GBSA'nın tamamı bu pakette: antechamber, parmchk2, tleap, sander ve MMPBSA.py. Ayrı bir MMPBSA kurulumu yok.": 'All of MM-GBSA is in this package: antechamber, parmchk2, tleap, sander and MMPBSA.py. There is no separate MMPBSA installation.',
    'MD ligand parametrizasyonu (GAFF2/AM1-BCC). AmberTools ile aynı ortama kurulur: {}.': 'MD ligand parameterisation (GAFF2/AM1-BCC). Installed into the same environment as AmberTools: {}.',
    'MD motoru. Kaynaktan, CUDA ile, ev dizinine derler (sudo gerekmez). Derleme uzun sürer.': 'MD engine. Builds from source with CUDA into your home directory (no sudo needed). The build takes a long time.',
    "conda-forge'daki paket CPU derlemesidir ve GPU'nuzu kullanmaz; bu yüzden kaynaktan derleniyor. Kuvvet alanları (ff19SB dahil) GROMACS'in kendisiyle gelir, ayrıca kurulmaz.": 'The conda-forge package is a CPU build and will not use your GPU, which is why this builds from source. The force fields (ff19SB included) ship with GROMACS itself and are not installed separately.',
    'Format dönüşümü (pdbqt/sdf → mol2). AmberTools ve acpype kurulumlarıyla birlikte gelir.': 'Format conversion (pdbqt/sdf → mol2). Comes along with the AmberTools and acpype installations.',
    "Vina-ACO'yu klonlayıp derler (CMake + Boost gerekir). Kuyruğa bir iş olarak girer; ilerlemesi İşler sekmesinde.": 'Clones and builds Vina-ACO (needs CMake + Boost). It is queued as a job; follow its progress in the Jobs tab.',
    "Kaynaktan, CUDA ile, ~/tools altına derler (sudo gerekmez). Kuvvet alanları GROMACS'in kendisiyle gelir, ayrıca kurulmaz.": 'Builds from source with CUDA into ~/tools (no sudo needed). The force fields ship with GROMACS itself and are not installed separately.',
    'AutoSite ile bağlanma cebini bul ve kutuyu doldur': 'Find the binding pocket with AutoSite and fill in the box',
    "ACO'da bu bağımsız koloni sayısıdır (Vina MC'deki anlamı değil); 0 bırakılırsa vina_aco kendi varsayılanını kullanır.": 'In ACO this is the number of independent colonies (not what it means in Vina MC); left at 0, vina_aco uses its own default.',
    "ACO'da bağımsız koloni sayısı; 0 -> ön ayardan.": 'Number of independent colonies in ACO; 0 -> from the preset.',
    "Vina MC'de arama yoğunluğu (stok varsayılan 8).": 'Search exhaustiveness in Vina MC (stock default 8).',
    "Değerler alana işlendi. Kaydetmek için 'Yolu Doğrula' butonunu kullanabilirsiniz.": "The values were written into the fields. Use 'Validate paths' to save them.",
    "Reseptör tleap'e otomatik hazırlanır: disülfitler CYX'e, metale bakan histidinler HID/HIE'ye çevrilir ve ne yapıldığı loga yazılır. tleap bunları PDB'den kendisi çıkaramaz.": 'The receptor is prepared for tleap automatically: disulfides become CYX, metal-facing histidines become HID/HIE, and what was changed goes into the log. tleap cannot infer any of this from a PDB.',
    'Bu sayı bir yeniden sıralama ölçüsüdür, mutlak bağlanma serbest enerjisi değil: tek kareden hesaplanır, entropi içermez ve işaretiyle büyüklüğü minimizasyon seçimlerine duyarlıdır. Ki/IC50 ile karşılaştırırken sıralamaya bakın, değere değil.': 'This number is a rescoring metric, not an absolute binding free energy: it comes from a single frame, carries no entropy, and both its sign and magnitude are sensitive to the minimisation choices. When comparing with Ki/IC50, look at the ranking, not the value.',
    'Reseptör alanını doldurmadım: docking reseptörü PDBQT, tleap ise hidrojenli bir PDB istiyor. MM-GBSA sekmesinde reseptörün PDB halini seçin.': 'The receptor field was left empty: the docking receptor is a PDBQT, while tleap wants a PDB with hydrogens. Pick the PDB form of the receptor on the MM-GBSA tab.',
    '{} poz aktarıldı.': '{} pose(s) sent.',
    "MD'ye aktarıldı": 'Sent to MD',
    'Seçilen yapı panellere yazıldı:': 'The selected structure was written to the panels:',
    "Bu bir mmCIF. Docking için PDBQT'ye, MD/MM-GBSA için hidrojenli PDB'ye çevirmeniz gerekiyor; hangi zincirin ve iyonların kalacağına otomatik karar vermiyorum.": 'This is an mmCIF. You need to convert it to PDBQT for docking and to a PDB with hydrogens for MD/MM-GBSA; which chain and which ions to keep is not decided automatically.',
    "mol2'deki kısmi yüklerin toplamını en yakın tam sayıya yuvarlar. Yük yanlışsa antechamber/sqm başka bir molekülü parametrize eder ve bunu hiçbir yerde söylemez.": 'Rounds the sum of the partial charges in the mol2 to the nearest integer. If the charge is wrong, antechamber/sqm parameterises a different molecule and says so nowhere.',
    'Topoloji, kutu, çözücü ve index üretilir; EM/NVT/NPT/üretim koşulmaz. Sistemi başka bir makinede (örn. kümede) koşacaksanız.': 'Builds the topology, box, solvent and index; does not run EM/NVT/NPT/production. For when you will run the system on another machine, e.g. a cluster.',
    "İş yarıda kalırsa aynı işi yeniden başlatmak kaldığı yerden devam eder: tamamlanmış adımlar atlanır, üretim checkpoint'ten (-cpi) sürer.": 'If a job stops halfway, restarting the same job resumes it: completed steps are skipped and production continues from the checkpoint (-cpi).',
    "Ligand her durumda GAFF2 / AM1-BCC ile parametrize edilir (acpype). Protein kuvvet alanları ve su modelleri kurulu GROMACS'ten okunuyor": 'The ligand is always parameterised with GAFF2 / AM1-BCC (acpype). Protein force fields and water models are read from the installed GROMACS',
    '; gmx bulunamadı, yedek liste gösteriliyor.': '; gmx not found, showing a fallback list.',
    'Uyarı: {ff} kuvvet alanı {native} suyu içinde türetildi; {water} ile koşmak parametrizasyonun dışına çıkmaktır. Kasıtlı bir karşılaştırma yapmıyorsan geri al.': 'Warning: the {ff} force field was derived in {native} water; running it with {water} steps outside its parameterisation. Revert unless this is a deliberate comparison.',
    "Uyarı: AF3 SMILES'taki stereo etiketlerini yok sayar. Kiral bir merkez varsa (örn. dihidropirazol C5) elini rastgele seçer ve merkezi düzleştirebilir; pLDDT/ipTM bundan etkilenmez, yani normal kontroller sorunu göstermez. Çıkan yapının stereokimyasını ayrıca denetleyin.": 'Warning: AF3 ignores stereo tags in SMILES. If there is a chiral centre (e.g. the dihydropyrazole C5) it picks the handedness at random and may planarise the centre; pLDDT/ipTM are unaffected, so the usual checks will not reveal it. Verify the stereochemistry of the output structure separately.',
    'CCD kodları. Katalitik bir metal varsa mutlaka ekleyin: metalsiz katlanan bir aktif bölge gerçeğe uymaz.': 'CCD codes. Always add a catalytic metal if there is one: an active site folded without it does not match reality.',
    "PDB'den yapısal şablon. AF3 en fazla 4 tanesini kullanır (pipeline.py'de sabit); daha fazlasını istemek sessizce ilk 4'ünü kullanır.": 'Structural templates from the PDB. AF3 uses at most 4 (hard-coded in pipeline.py); asking for more silently uses the first 4.',
    "AF3 bir koşudaki bütün tohumları bellekte tutup sona kadar hiçbir şey yazmıyor: 50 tohumluk koşu 49'uncuda ölürse elde hiçbir şey kalmaz. Partiler diske inerek ilerler ve iş yeniden başlatılırsa kaldığı yerden devam eder.": 'AF3 keeps every seed of a run in memory and writes nothing until the end: a 50-seed run that dies on the 49th leaves you with nothing. Batches land on disk as they go, and a restarted job resumes where it left off.',
    'kaba tahmin: tohum başına ~{per} sn, toplam ~{total} dk ({seeds} tohum)': 'rough estimate: ~{per} s per seed, ~{total} min total ({seeds} seeds)',
    'public_databases boş görünüyor: AF3 kendi hattını koşarsa tek-sekans moduna düşer ve sonuç kullanılamaz. İş başlatılmaz.': 'public_databases looks empty: if AF3 runs its own pipeline it falls back to single-sequence mode and the result is unusable. The job will not start.',
    "public_databases boş: AF3'ün kendi veri hattı burada tek-sekans moduna düşer. ColabFold MSA'sını kullanın.": "public_databases is empty: AF3's own data pipeline falls back to single-sequence mode here. Use the ColabFold MSA instead.",
    'Tek-sekans modu: aynı girdide pTM 0.46 / ligand ipTM 0.06 gözlendi. Yalnızca hızlı bir sağlama için anlamlı.': 'Single-sequence mode: pTM 0.46 / ligand ipTM 0.06 were observed on the same input. Only meaningful as a quick sanity check.',
    'Toplam süre: {} sn': 'Total time: {} s',
    'docking pozu (.pdbqt) ya da .mol2 / .sdf': 'docking pose (.pdbqt) or .mol2 / .sdf',
    'Ligand pozu': 'Ligand pose',
    'a3m temizlenemedi': 'could not clean the a3m',
    'Vina-ACO ikilisi': 'Vina-ACO binary',
    'Durduruluyor…': 'Stopping…',
    'Ortam': 'Environment',
    'fast — yüksek hacimli tarama': 'fast — high-throughput screening',
    'balanced — genel kullanım (varsayılan)': 'balanced — general use (default)',
    'accurate — poz tahmini, esnek ligandlar': 'accurate — pose prediction, flexible ligands',
    'top-1 %36.7 · ~0.63 s/ligand — tarama hızı için': 'top-1 36.7% · ~0.63 s/ligand — for screening speed',
    "top-1 %41.7 · ~0.83 s/ligand — Vina exh 1'e yakın doğruluk, ~9 kat az değerlendirme": 'top-1 41.7% · ~0.83 s/ligand — accuracy close to Vina exh 1, ~9x fewer evaluations',
    'top-1 %47.0 · ~2.19 s/ligand — Vina exh 8 (%50.4, ~37.9 s) ile kıyaslanabilir': 'top-1 47.0% · ~2.19 s/ligand — comparable to Vina exh 8 (50.4%, ~37.9 s)',
    "QtWebEngine bulunamadı:": "QtWebEngine not found:",
    "ADFRsuite, '{}' adlı ayrı bir conda ortamına kurulacak (HCC kanalı, ~100 MB).":
        "ADFRsuite will be installed into a separate conda environment named '{}' (HCC channel, ~100 MB).",
    'AutoSite ikilisi (ADFRsuite/bin/autosite)':
        'AutoSite binary (ADFRsuite/bin/autosite)',
    'AutoSite kurulumu':
        'AutoSite installation',
    'AutoSite yolu kaydedildi:':
        'AutoSite path saved:',
    "Ayrı ortam, çünkü demet kendi Python'unu taşıyor ve AmberTools ortamına karıştırmak onun bağımlılıklarını bozabilir.":
        "A separate environment, because the suite carries its own Python and mixing it into the AmberTools environment can break that environment's dependencies.",
    "Bağlanma cebini otomatik bulur (Docking sekmesindeki 'Cebi bul'). ADFRsuite'in bir parçası; zorunlu değil, kutuyu elle de girebilirsiniz. Ortam: {}.":
        "Finds the binding pocket automatically ('Find pocket' on the Docking tab). Part of ADFRsuite; optional, you can also enter the box by hand. Environment: {}.",
    'Kurulum penceresi…':
        'Installation window…',
    'Yolu göster…':
        'Choose path…',
    'Yolu göster':
        'Choose path',
    'Alternatif konum:':
        'Alternate location:',
    'Atom':
        'Atoms',
    'AutoGrid girdisi (.gpf) de yaz':
        'Also write the AutoGrid input (.gpf)',
    'AutoGrid girdisi (.gpf) kutu gerektiriyor ama ne referans ligand verildi ne de Docking sekmesinde bir kutu var. Meeko bu yüzden düşer.':
        'The AutoGrid input (.gpf) needs a box, but no reference ligand was given and the Docking tab has no box either. Meeko fails for this reason.',
    'Ayrı ortam, çünkü Meeko güncel RDKit istiyor; AmberTools kendi sürümüne bağlı ve ikisi aynı ortamda çakışıyor.':
        'A separate environment, because Meeko wants a current RDKit while AmberTools is pinned to its own version, and the two conflict in one environment.',
    'Bir çıktı klasörü seçin.':
        'Choose an output folder.',
    'Birden çok girdi aynı molekül adını taşıyabilir; çıktı adı molekül adından türetildiği için çakışanlara girdi adı eklenir ve işin sonunda kaç tane olduğu yazılır.':
        'Several inputs can carry the same molecule name; since the output name comes from the molecule name, colliding ones get the input name appended and the count is reported at the end of the job.',
    'Boş':
        'Empty',
    'Bu klasörde tanınan ligand girdisi yok ({}).':
        'This folder holds no recognised ligand input ({}).',
    'Docking motoru:':
        'Docking engine:',
    'Dolgu:':
        'Padding:',
    'GPU araması:':
        'GPU search:',
    'Gerekli: git, make, gcc, Boost, OpenCL başlıkları ve libOpenCL.':
        'Needed: git, make, gcc, Boost, the OpenCL headers and libOpenCL.',
    'Girdi yok':
        'No input',
    'Hazırlanan ligandlar Docking sekmesine bağlandı: {}':
        'Prepared ligands wired to the Docking tab: {}',
    'Hazırlık':
        'Preparation',
    'Hazırlık sekmesinin tamamı: SDF/MOL2/MOL/PDB ve SMILES → PDBQT. scrub.py ile birlikte gelir (3B koordinat ve protonasyon). Ortam: {}.':
        'The whole Preparation tab: SDF/MOL2/MOL/PDB and SMILES → PDBQT. Ships with scrub.py (3D coordinates and protonation). Environment: {}.',
    'Hiçbir şey çıkarılmadı.':
        'Nothing was removed.',
    'Kalan atom: {}':
        'Atoms kept: {}',
    'Kalsın':
        'Keep',
    'Kalıntı':
        'Residue',
    "Kutu referansı verilmedi. Reseptör PDBQT'si yine yazılır ama kutuyu Docking sekmesinde elle girmeniz (ya da AutoSite ile bulmanız) gerekir.":
        'No box reference was given. The receptor PDBQT is still written, but you will have to enter the box by hand on the Docking tab (or find it with AutoSite).',
    'Kutu referansı:':
        'Box reference:',
    'Kutu yok':
        'No box',
    'Ligand dosyaları':
        'Ligand files',
    'Ligand girdileri':
        'Ligand inputs',
    'Ligand klasörü':
        'Ligand folder',
    'Ligandlar → PDBQT':
        'Ligands → PDBQT',
    'Ligandları hazırla':
        'Prepare ligands',
    'Makefile kendi makinesine göre sabitlenmiş bir WORK_DIR ile geliyor; iş bunu klonlandığı yere göre düzeltiyor.':
        "The Makefile ships with a WORK_DIR hardcoded to its author's machine; the job rewrites it to where the repo was cloned.",
    'Makrosiklikleri katı tut':
        'Keep macrocycles rigid',
    "Meeko 3B koordinat ve doğru protonasyon bekler, kendisi üretmez. Kapatırsanız 2B bir SDF sessizce düzlemsel bir PDBQT'ye dönüşür ve docking anlamsız olur.":
        'Meeko expects 3D coordinates and correct protonation; it does not generate them. Turn this off and a 2D SDF silently becomes a planar PDBQT, which makes the docking meaningless.',
    'Meeko bu dosyayla çalıştırılsın mı?':
        'Run Meeko on this file?',
    'Meeko bulunamadı':
        'Meeko not found',
    'Meeko bulunamadı — Araçlar → Kurulum ve ortam… → Meeko kur':
        'Meeko not found — Tools → Installation and environment… → Install Meeko',
    'Meeko eksik atomlu ya da tanımadığı kalıntıları kendi kararıyla atar. İşi yürütür ama neyin gittiğini logdan okumak gerekir.':
        'Meeko drops residues with missing atoms, or ones it does not recognise, on its own judgement. It gets the job done, but you have to read the log to see what went.',
    'Meeko hazır':
        'Meeko ready',
    "Meeko kurulu değil. '{}' ortamına şimdi kurulsun mu?":
        "Meeko is not installed. Install it into the '{}' environment now?",
    'Meeko kurulumu':
        'Meeko installation',
    "Meeko, RDKit ve Open Babel '{}' adlı ayrı bir conda ortamına kurulacak.":
        "Meeko, RDKit and Open Babel will be installed into a separate conda environment named '{}'.",
    'Motor ikilisi:':
        'Engine binary:',
    'OpenCL çekirdekleri (Kernel*_Opt.bin) ikilinin yanında yok; ilk koşu onları derler ya da yol verilmezse çöker.':
        'The OpenCL kernels (Kernel*_Opt.bin) are not next to the binary; the first run compiles them, or crashes if the path is not passed.',
    'Paralel arama hattı sayısı. Büyük kutuda GPU belleğini doldurabilir; 8000 bu makinede sorunsuz çalıştı.':
        'Number of parallel search lanes. A large box can fill GPU memory; 8000 ran without trouble on this machine.',
    'QuickVina2-GPU kurulumu':
        'QuickVina2-GPU installation',
    "QuickVina2-GPU'nun OpenCL çekirdekleri eksik ({}). İkilinin yanında olmaları gerekiyor; kurulum işini yeniden çalıştırın.":
        "QuickVina2-GPU's OpenCL kernels are missing ({}). They have to sit next to the binary; run the installation job again.",
    'Referans ligand':
        'Reference ligand',
    'Reseptör hazırlanınca Docking sekmesinde kullanılacak: {}':
        'Once prepared, the receptor will be used on the Docking tab: {}',
    'Reseptör → PDBQT':
        'Receptor → PDBQT',
    'Reseptörü hazırla':
        'Prepare receptor',
    'SMILES girdisi 3B koordinat üretmeyi gerektiriyor ama scrub.py bulunamadı. Bu girdiler atlanacak.':
        'SMILES input requires generating 3D coordinates, but scrub.py was not found. Those inputs will be skipped.',
    'Suyla hidratla (-w)':
        'Hydrate with water (-w)',
    'Temizleme düştü':
        'Cleaning failed',
    'Temizlenen yapı':
        'Cleaned structure',
    'Tutulan het kalıntılar: {}':
        'Het residues kept: {}',
    'Tüm dosyalar':
        'All files',
    'Vina-GPU-2.1 {} altına klonlanıp QuickVina2-GPU derlenecek.':
        'Vina-GPU-2.1 will be cloned under {} and QuickVina2-GPU built.',
    'Yapı':
        'Structure',
    'Yapı dosyası':
        'Structure file',
    'Yapı yok':
        'No structure',
    'Yapı:':
        'Structure:',
    'Yapıyı tara':
        'Survey structure',
    'Yük modeli:':
        'Charge model:',
    'Zincir:':
        'Chain:',
    'boş = hepsi':
        'empty = all',
    'boş = hepsi, örn. A veya A,B':
        'empty = all, e.g. A or A,B',
    'derinlik':
        'depth',
    'glikan var ({}) — Meeko bunlarda durur, işareti kaldırın':
        'glycans present ({}) — Meeko stops on these, clear their checkbox',
    'hat':
        'lanes',
    'ikili bulunamadı (Araçlar → Kurulum ve ortam)':
        'binary not found (Tools → Installation and environment)',
    'ko-kristal ligand ({}) varsayılan olarak ÇIKARILIYOR; tutarsanız cep kapalı kalır':
        'the co-crystal ligand ({}) is REMOVED by default; keep it and the pocket stays blocked',
    'kristal yapı (.pdb / .cif)':
        'crystal structure (.pdb / .cif)',
    'referans ligand PDB — kutu bunu sarar (önerilen)':
        'reference ligand PDB — the box envelops it (recommended)',
    'scrub.py ile 3B koordinat ve protonasyon üret':
        'Generate 3D coordinates and protonation with scrub.py',
    'scrub.py yok':
        'scrub.py missing',
    'scrub.py yok: SMILES girdisi ve protonasyon kullanılamaz':
        'scrub.py missing: SMILES input and protonation are unavailable',
    'scrub.py yok: SMILES girdisi ve protonasyon çalışmaz, 3B hazır girdiler çalışır.':
        'scrub.py missing: SMILES input and protonation will not work; inputs that are already 3D will.',
    'sezgisel':
        'heuristic',
    'yok':
        'none',
    'zincir':
        'chain',
    '{} hidrojen':
        '{} hydrogens',
    '{} ikilisi':
        '{} binary',
    '{} ikilisi bulunamadı.':
        '{} binary not found.',
    '{} kalıntıda alternatif konum':
        'alternate locations in {} residues',
    '{} model (ilki kullanılır)':
        '{} models (the first is used)',
    '{} protein atomu, zincir {}':
        '{} protein atoms, chain {}',
    'Çıkar':
        'Remove',
    'Çıkarılan: {}':
        'Removed: {}',
    'Çıktı klasörü':
        'Output folder',
    'Çıktı klasörü:':
        'Output folder:',
    'Çıktı yok':
        'No output',
    'Önce Docking sekmesinde kutuyu girin (ya da AutoSite ile bulun), veya bir referans ligand seçin.':
        'Enter the box on the Docking tab first (or find it with AutoSite), or choose a reference ligand.',
    'Önce bir yapı dosyası seçin.':
        'Choose a structure file first.',
    'Önce en az bir ligand dosyası ekleyin.':
        'Add at least one ligand file first.',
    'İkinci docking motoru: OpenCL, binlerce paralel arama hattı. Kütüphane taraması için hızlı. Depoyu klonlar ve derler (make, gcc, OpenCL).':
        'A second docking engine: OpenCL, thousands of parallel search lanes. Fast for library screening. Clones the repository and builds it (make, gcc, OpenCL).',
    'Şablona uymayan kalıntıları sil (-a) — riskli':
        'Delete residues that do not match a template (-a) — risky',
    'ko-kristal ligand':
        'co-crystal ligand',
    'metal iyonu':
        'metal ion',
    'glikan':
        'glycan',
    'kriyo/tampon':
        'cryo/buffer',
    'su':
        'water',
    'diğer':
        'other',
    '{} derleme':
        'Building {}',
    '{} ikilisini klonlayıp derler. Kuyruğa bir iş olarak girer; ilerlemesi İşler sekmesinde.':
        'Clones and builds the {} binary. It enters the queue as a job; follow it on the Jobs tab.',
    '{} kur':
        'Install {}',
    '{} kurulumu':
        '{} installation',
    '{} {} altına kurulacak ve derlenecek.':
        '{} will be installed under {} and built.',
})
