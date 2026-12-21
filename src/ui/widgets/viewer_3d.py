from ui.preferences import t
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QPushButton, QFileDialog, QMessageBox, QLabel
)
from PySide6.QtCore import QUrl, Qt
import json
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


def _static_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "static"


def _read(path: str) -> str:
    if not path:
        return ""
    try:
        with open(path, "r") as fh:
            return fh.read()
    except Exception:
        return ""


# Tek sayfa. Tuval pencereyle birlikte boyutlaniyor ve piksel orani 1'e
# sabitleniyor: 3Dmol varsayilan olarak devicePixelRatio kullanip
# 900x700'luk bir paneli 1800x1400 cizdiriyordu, yani dort kat fazla
# piksel. Entegre GPU'da donme hissedilir olcude takiliyordu.
_PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  html,body{margin:0;padding:0;height:100%;background:__BG__;overflow:hidden}
  #vp{position:absolute;inset:0}
  #msg{position:absolute;inset:0;display:none;align-items:center;
       justify-content:center;color:#9aa3b2;font:14px sans-serif;text-align:center}
</style>
<script src="__JS__"></script>
</head><body>
<div id="vp"></div><div id="msg"></div>
<script>
var viewer = null, bg = "__BG__";

function ready(){ return typeof $3Dmol !== "undefined"; }

function ensure(){
  if (viewer || !ready()) return viewer;
  // upscale:false -- 3Dmol varsayilan olarak tuvali en az 2x piksel
  // oraniyla ciziyor (setSize icinde: _upscale && dpr<2 => dpr=2).
  // 1.25 oranli bir ekranda bu, gereginden 2.5 kat fazla fragment isi
  // demek; entegre GPU'da donme hissediliyordu. Kenar yumusatma
  // (antialias) acik kaliyor, yalnizca super ornekleme kapaniyor.
  viewer = $3Dmol.createViewer(document.getElementById("vp"),
                               {backgroundColor: bg, antialias: true, upscale: false});
  window.addEventListener("resize", function(){
    try { viewer.resize(); viewer.render(); } catch(e) {}
  });
  return viewer;
}

function msSetBackground(c){
  bg = c; document.body.style.background = c;
  if (ensure()) { viewer.setBackgroundColor(c); viewer.render(); }
}

function msMessage(text){
  var m = document.getElementById("msg");
  m.textContent = text; m.style.display = "flex";
  document.getElementById("vp").style.display = "none";
}

function msClear(){
  document.getElementById("msg").style.display = "none";
  document.getElementById("vp").style.display = "block";
  if (ensure()) { viewer.removeAllModels(); viewer.render(); }
}

function msShow(rec, lig){
  if (!ensure()) { setTimeout(function(){ msShow(rec, lig); }, 120); return; }
  document.getElementById("msg").style.display = "none";
  document.getElementById("vp").style.display = "block";
  viewer.removeAllModels();
  var i = 0;
  if (rec) { viewer.addModel(rec, "pdbqt");
             viewer.setStyle({model: i}, {cartoon: {color: "lightgrey"}}); i++; }
  if (lig) { viewer.addModel(lig, "pdbqt");
             viewer.setStyle({model: i}, {stick: {colorscheme: "greenCarbon"}}); }
  viewer.zoomTo();
  viewer.resize();
  viewer.render();
}
</script></body></html>
"""

class Viewer3D(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.btn_save = QPushButton(t("3D Görüntüyü Kaydet"))
        layout.addWidget(self.btn_save)

        self.web = None
        if QWebEngineView is None:
            self.btn_save.setEnabled(False)
            msg = QLabel(
                t("3D görüntüleyici kapalı.") + "\n\n"
                + t("QtWebEngine bulunamadı:") + "\n"
                + f"{WEBENGINE_ERROR}\n\n"
                + t("Kurmak için:") + "\n"
                "    pip install PySide6-Addons\n\n"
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
        self._page_ready = False
        self._pending: tuple[str, str] | None = None
        self.btn_save.clicked.connect(self.save_screenshot)
        self.web.loadFinished.connect(self._on_load)
        self._build_page()

    def _bg_color(self) -> str:
        from ui import theme

        return theme.THEMES.get(
            theme.current_mode(), theme.DARK
        )["surface"]

    # ---------------------------------------------------------------
    # Sahne bir kez kuruluyor, sonra yerinde guncelleniyor.
    #
    # Eskiden her poz secimi setHtml() ile sayfayi bastan yukluyordu:
    # 524 KB'lik 3Dmol yeniden ayristiriliyor, WebGL baglami yikilip
    # yeniden yaratiliyor ve sahne sifirdan kuruluyordu. Tabloda pozlar
    # arasinda gezerken gorulen donma buydu. Simdi model degistirmek
    # yalnizca bir JS cagrisi.
    # ---------------------------------------------------------------

    def _build_page(self):
        if self.web is None:
            return
        bg = self._bg_color()
        self.web.setHtml(_PAGE.replace("__BG__", bg).replace("__JS__", self._js_url),
                         QUrl.fromLocalFile(str(_static_dir()) + "/"))

    def _on_load(self, ok: bool):
        self._page_ready = bool(ok)
        if ok:
            self._apply_bg()
            if self._pending is not None:
                rec, lig = self._pending
                self._pending = None
                self._send(rec, lig)

    def _apply_bg(self):
        if self.web is None or not self._page_ready:
            return
        self.web.page().runJavaScript(
            f"window.msSetBackground && msSetBackground({json.dumps(self._bg_color())})")

    def set_theme(self, mode: str = ""):
        """Tema degisince arka plani guncelle (sahneyi yeniden kurmadan)."""
        self._apply_bg()

    def clear(self):
        if self.web is None:
            return
        self._pending = None
        if self._page_ready:
            self.web.page().runJavaScript("window.msClear && msClear()")

    def show_complex(self, receptor_path: str, ligand_path: str):
        if self.web is None:
            return
        rec_txt = _read(receptor_path)
        lig_txt = _read(ligand_path)
        if not rec_txt and not lig_txt:
            if self._page_ready:
                self.web.page().runJavaScript(
                    "window.msMessage && msMessage("
                    + json.dumps(t("Ligand veya reseptör yüklenemedi.")) + ")")
            return
        if not self._page_ready:
            self._pending = (rec_txt, lig_txt)   # sayfa yuklenince gonderilecek
            return
        self._send(rec_txt, lig_txt)

    def _send(self, rec_txt: str, lig_txt: str):
        self.web.page().runJavaScript(
            f"window.msShow && msShow({json.dumps(rec_txt)}, {json.dumps(lig_txt)})")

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
