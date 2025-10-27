from PySide6.QtWidgets import QWidget, QVBoxLayout, QPushButton, QFileDialog, QMessageBox
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtCore import QUrl
from pathlib import Path
import py3Dmol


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
        self.web = QWebEngineView()
        settings = self.web.settings()
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        layout.addWidget(self.web)
        self._js_url = _default_js_url()
        self.btn_save.clicked.connect(self.save_screenshot)

    def show_complex(self, receptor_path: str, ligand_path: str):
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
