from ui.preferences import t
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QPushButton, QFileDialog, QMessageBox, QLabel
)
from PySide6.QtCore import QUrl, Qt
from pathlib import Path

# QtWebEngine PySide6'nin ayri bir parcasi (PySide6-Addons); yalnizca
# PySide6-Essentials kurulu bir ortamda yok. Eskiden bu, arayuzun tamami
# acilmadan ImportError ile dusmesine yol aciyordu -- docking ve MD'nin
# 3D goruntuleyiciye ihtiyaci olmadigi halde. Simdi eksikse yerine bir
# aciklama konuyor, geri kalan arayuz calisiyor.
try:
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebEngineCore import QWebEngineSettings
    WEBENGINE_ERROR = ""
except Exception as _e:          # ImportError ya da eksik sistem kutuphanesi
    QWebEngineView = None
    QWebEngineSettings = None
    WEBENGINE_ERROR = str(_e)

try:
    import py3Dmol
except Exception as _e:
    py3Dmol = None
    if not WEBENGINE_ERROR:
        WEBENGINE_ERROR = str(_e)


def _default_js_url() -> str:
    """Return local 3Dmol.js path if available, fall back to CDN."""
    static_dir = Path(__file__).resolve().parent.parent / "static"
    local_js = static_dir / "3Dmol-min.js"
    if local_js.exists():
        return QUrl.fromLocalFile(str(local_js)).toString()
    return "https://cdn.jsdelivr.net/npm/3dmol@2.5.3/build/3Dmol-min.js"

class Viewer3D(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.btn_save = QPushButton(t("3D Görüntüyü Kaydet"))
        layout.addWidget(self.btn_save)

        self.web = None
        if QWebEngineView is None or py3Dmol is None:
            self.btn_save.setEnabled(False)
            msg = QLabel(
                t("3D görüntüleyici kapalı.") + "\n\n"
                + t("QtWebEngine ya da py3Dmol bulunamadı:") + "\n"
                + f"{WEBENGINE_ERROR}\n\n"
                + t("Kurmak için:") + "\n"
                "    pip install PySide6-Addons py3Dmol\n\n"
                + t("Docking, AlphaFold3, MM-GBSA ve MD bundan etkilenmez.")
            )
            msg.setWordWrap(True)
            msg.setAlignment(Qt.AlignCenter)
            msg.setObjectName("hint")
            layout.addWidget(msg, 1)
            return

        self.web = QWebEngineView()
        settings = self.web.settings()
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        layout.addWidget(self.web)
        self._js_url = _default_js_url()
        self.btn_save.clicked.connect(self.save_screenshot)
        self.clear()

    def _bg_color(self) -> str:
        from ui import theme

        return theme.THEMES.get(
            theme.current_mode(), theme.DARK
        )["surface"]

    def clear(self):
        """Henuz yapi yokken paneli tema rengine boya."""
        if self.web is None:
            return
        self.web.setHtml(
            f"<html><body style='background:{self._bg_color()};margin:0'>"
            "</body></html>"
        )

    def show_complex(self, receptor_path: str, ligand_path: str):
        if self.web is None:
            return
        # Dosyaları oku
        try:
            with open(receptor_path, "r") as f:
                rec_txt = f.read()
        except Exception:
            rec_txt = ""
        try:
            with open(ligand_path, "r") as f:
                lig_txt = f.read()
        except Exception:
            lig_txt = ""

        if not rec_txt and not lig_txt:
            self.web.setHtml(
                f"<html><body style='background:{self._bg_color()};"
                f"color:#9aa3b2;font-family:sans-serif'>"
                + t("Ligand veya reseptör yüklenemedi.") + "</body></html>"
            )
            return

        width = max(self.width(), 600) or 600
        height = max(self.height(), 500) or 500

        # 3D sahne
        view = py3Dmol.view(
            width=width,
            height=height,
            js=self._js_url,
        )
        # Sabit beyaz, koyu temada panelin ortasinda parlak bir dikdortgen
        # birakiyordu. Arka plan temadan geliyor; molekul renkleri (gri
        # kartus, yesil karbon) her iki temada da okunuyor.
        view.setBackgroundColor(self._bg_color())
        model_index = 0
        if rec_txt:
            view.addModel(rec_txt, "pdbqt")
            view.setStyle({"model": model_index}, {"cartoon": {"color": "lightgrey"}})
            model_index += 1
        if lig_txt:
            view.addModel(lig_txt, "pdbqt")
            view.setStyle({"model": model_index}, {"stick": {"colorscheme": "greenCarbon"}})

        view.zoomTo()
        html = view._make_html()  # py3Dmol sahnesini HTML olarak üretir
        # py3Dmol'un gövdesi varsayılan beyaz. setBackgroundColor yalnızca
        # WebGL tuvalini boyuyor; WebGL açılamazsa (sürücü yoksa, uzak
        # oturumda) geriye koyu temanın ortasında beyaz bir dikdörtgen
        # kalıyordu. Gövdeyi de boyuyoruz.
        bg = self._bg_color()
        html = html.replace(
            "<body>", f"<body style='background:{bg};margin:0'>", 1
        )
        if "<body" not in html:
            html = f"<style>body{{background:{bg};margin:0}}</style>" + html
        static_dir = Path(__file__).resolve().parent.parent / "static"
        base_url = QUrl.fromLocalFile(str(static_dir) + "/")
        self.web.setHtml(html, base_url)

    def save_screenshot(self):
        if self.web is None:
            return
        pixmap = self.web.grab()
        if pixmap.isNull():
            QMessageBox.warning(self, t("Kaydetme Hatası"), t("Görüntü alınamadı."))
            return
        filename, _ = QFileDialog.getSaveFileName(
            self,
            t("3D Görüntüyü Kaydet"),
            "complex_3d.png",
            t("PNG Dosyaları (*.png);;JPEG Dosyaları (*.jpg *.jpeg);;Tüm Dosyalar (*)"),
        )
        if not filename:
            return
        if pixmap.save(filename):
            QMessageBox.information(self, t("Kaydedildi"), t("3D görüntü kaydedildi."))
        else:
            QMessageBox.warning(self, t("Kaydetme Hatası"), t("Dosya kaydedilemedi."))
