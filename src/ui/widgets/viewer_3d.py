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
        self.btn_save = QPushButton("3D Görüntüyü Kaydet")
        layout.addWidget(self.btn_save)

        self.web = None
        if QWebEngineView is None or py3Dmol is None:
            self.btn_save.setEnabled(False)
            msg = QLabel(
                "3D görüntüleyici kapalı.\n\n"
                "QtWebEngine ya da py3Dmol bulunamadı:\n"
                f"{WEBENGINE_ERROR}\n\n"
                "Kurmak için:\n"
                "    pip install PySide6-Addons py3Dmol\n\n"
                "Docking, AlphaFold3, MM-GBSA ve MD bundan etkilenmez."
            )
            msg.setWordWrap(True)
            msg.setAlignment(Qt.AlignCenter)
            msg.setStyleSheet("color: palette(mid);")
            layout.addWidget(msg, 1)
            return

        self.web = QWebEngineView()
        settings = self.web.settings()
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        layout.addWidget(self.web)
        self._js_url = _default_js_url()
        self.btn_save.clicked.connect(self.save_screenshot)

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
            self.web.setHtml("<html><body>Ligand veya reseptör yüklenemedi.</body></html>")
            return

        width = max(self.width(), 600) or 600
        height = max(self.height(), 500) or 500

        # 3D sahne
        view = py3Dmol.view(
            width=width,
            height=height,
            js=self._js_url,
        )
        view.setBackgroundColor("white")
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
        static_dir = Path(__file__).resolve().parent.parent / "static"
        base_url = QUrl.fromLocalFile(str(static_dir) + "/")
        self.web.setHtml(html, base_url)

    def save_screenshot(self):
        if self.web is None:
            return
        pixmap = self.web.grab()
        if pixmap.isNull():
            QMessageBox.warning(self, "Kaydetme Hatası", "Görüntü alınamadı.")
            return
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "3D Görüntüyü Kaydet",
            "complex_3d.png",
            "PNG Dosyaları (*.png);;JPEG Dosyaları (*.jpg *.jpeg);;Tüm Dosyalar (*)",
        )
        if not filename:
            return
        if pixmap.save(filename):
            QMessageBox.information(self, "Kaydedildi", "3D görüntü kaydedildi.")
        else:
            QMessageBox.warning(self, "Kaydetme Hatası", "Dosya kaydedilemedi.")
