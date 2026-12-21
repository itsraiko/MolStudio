"""
Açılışta ortamı denetleyen iş parçacığı ve eksikleri gösteren bant.

Neden açılışta: eksik bir araç kendini şimdiye kadar ancak işin
ortasında, çoğu zaman dakikalar sonra belli ediyordu. Denetim ~3 saniye
sürüyor (her araç için bir alt süreç), o yüzden pencereyi bekletmeden
ayrı bir iş parçacığında koşuyor ve bitince bant beliriyor.

Bant kapatılabilir ama bir daha gösterme seçeneği yok: eksik araç
duruyorsa sonraki açılışta yine çıkar. Sessizce unutmak, bu hatanın ilk
baştaki haline geri dönmek olurdu.
"""
from __future__ import annotations

from ui.preferences import t
from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from core.preflight import Check, blocked_tabs, check_all, missing, warnings
from core.tools import checks_cancelled, resume_checks


# Koşan denetimler. Python tarafinda referans kalmazsa cop toplayici
# QThread'i koşarken yok ediyor.
_LIVE_THREADS: set = set()


class EnvCheckWorker(QObject):
    """Ortam denetimini arka planda koşturur."""

    done = Signal(list)
    finished = Signal()

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg

    def run(self):
        try:
            checks = check_all(self.cfg)
        except Exception as exc:  # denetim çökerse arayüz açık kalmalı
            checks = [Check(key="_error", name=t("Denetim"),
                            what="", needed_for=[], ok=False,
                            detail=t("denetim başarısız") + f": {exc}")]
        if checks_cancelled():
            # İptal edilmiş bir denetimin sonucu her aracı eksik gösterir;
            # bunu rapor etmek yanıltıcı olur. İptalde hiç yayınlamıyoruz:
            # pencere kapanırken alıcı çoktan yok olmuş olabilir ve emit
            # 'Signal source has been deleted' ile düşer.
            self.finished.emit()
            return
        self.done.emit(checks)
        self.finished.emit()


class EnvBanner(QWidget):
    """Pencerenin üstünde duran, eksikleri özetleyen ince şerit."""

    open_setup = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setVisible(False)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(10)

        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.btn_setup = QPushButton(t("Kurulum ve ortam…"))
        self.btn_close = QPushButton(t("Gizle"))
        self.btn_close.setFlat(True)

        row.addWidget(self.label, 1)
        row.addWidget(self.btn_setup)
        row.addWidget(self.btn_close)

        self.btn_setup.clicked.connect(self.open_setup)
        self.btn_close.clicked.connect(lambda: self.setVisible(False))

    def show_report(self, checks: list[Check]) -> bool:
        """Eksik ya da uyarı varsa bandı göster. Dönüş: gösterildi mi."""
        miss = missing(checks)
        warn = warnings(checks)
        if not miss and not warn:
            self.setVisible(False)
            return False

        parts: list[str] = []
        if miss:
            blocked = blocked_tabs(checks)
            names = ", ".join(c.name for c in miss)
            tabs = ", ".join(f"{tab} ({', '.join(names_)})"
                             for tab, names_ in sorted(blocked.items()))
            parts.append(f"<b>{len(miss)} {t('araç eksik')}:</b> {names}")
            if tabs:
                parts.append(t("Bu yüzden çalışmayan sekmeler") + f": {tabs}.")
        for c in warn:
            parts.append(f"<b>{c.name}:</b> {c.note}")

        self.label.setText(" ".join(parts))
        self.setObjectName("banner_warn" if miss else "banner_note")
        # Nesne adı değişince QSS yeniden uygulanmıyor; zorluyoruz.
        self.style().unpolish(self)
        self.style().polish(self)
        self.setVisible(True)
        return True


def start_env_check(window, cfg, callback=None) -> tuple[QThread, EnvCheckWorker]:
    """
    Denetimi başlat ve iş parçacığını döndür.

    Dönüş değerini saklamak şart: QThread'e Python tarafında referans
    kalmazsa çöp toplayıcı onu koşarken yok ediyor ve uygulama
    'QThread: Destroyed while thread is still running' ile düşüyor.
    """
    resume_checks()   # onceki bir iptal yeni denetimi bosa dusurmesin
    # Pencereye COCUK YAPMIYORUZ. Pencere, denetim surerken yok olursa
    # (kapanis zaman asimina ugrarsa) cocuk QThread de onunla birlikte
    # silinir ve 'QThread: Destroyed while thread is still running' ile
    # cokeriz. Bunun yerine _LIVE_THREADS canli tutuyor, is bitince
    # kendisi cikiyor.
    thread = QThread()
    worker = EnvCheckWorker(cfg)
    worker.moveToThread(thread)
    thread.started.connect(worker.run)
    worker.finished.connect(thread.quit)
    if callback is not None:
        worker.done.connect(callback)
    thread.finished.connect(worker.deleteLater)
    _LIVE_THREADS.add((thread, worker))
    thread.finished.connect(lambda: _LIVE_THREADS.discard((thread, worker)))
    thread.start()
    return thread, worker
