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

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from core.preflight import Check, blocked_tabs, check_all, missing, warnings


class EnvCheckWorker(QObject):
    """Ortam denetimini arka planda koşturur."""

    done = Signal(list)

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg

    def run(self):
        try:
            checks = check_all(self.cfg)
        except Exception as exc:  # denetim çökerse arayüz açık kalmalı
            checks = [Check(key="_error", name="Denetim",
                            what="", needed_for=[], ok=False,
                            detail=f"denetim başarısız: {exc}")]
        self.done.emit(checks)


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
        self.btn_setup = QPushButton("Kurulum ve ortam…")
        self.btn_close = QPushButton("Gizle")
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
            tabs = ", ".join(f"{t} ({', '.join(n)})"
                             for t, n in sorted(blocked.items()))
            parts.append(f"<b>{len(miss)} araç eksik:</b> {names}")
            if tabs:
                parts.append(f"Bu yüzden çalışmayan sekmeler: {tabs}.")
        for c in warn:
            parts.append(f"<b>{c.name}:</b> {c.note}")

        self.label.setText(" ".join(parts))
        self.setObjectName("banner_warn" if miss else "banner_note")
        # Nesne adı değişince QSS yeniden uygulanmıyor; zorluyoruz.
        self.style().unpolish(self)
        self.style().polish(self)
        self.setVisible(True)
        return True


def start_env_check(window, cfg) -> tuple[QThread, EnvCheckWorker]:
    """
    Denetimi başlat ve iş parçacığını döndür.

    Dönüş değerini saklamak şart: QThread'e Python tarafında referans
    kalmazsa çöp toplayıcı onu koşarken yok ediyor ve uygulama
    'QThread: Destroyed while thread is still running' ile düşüyor.
    """
    thread = QThread(window)
    worker = EnvCheckWorker(cfg)
    worker.moveToThread(thread)
    thread.started.connect(worker.run)
    worker.done.connect(thread.quit)
    thread.start()
    return thread, worker
