"""
Arayüz teması.

İki tema var: koyu (varsayılan) ve açık. İkisi de aynı stil sayfasından,
yalnızca renk sözlüğü değişerek üretiliyor — böylece birinde düzeltilen
bir ayrıntı ötekinde eksik kalmıyor.

"""
from __future__ import annotations

from PySide6.QtGui import QColor, QPalette

DARK = {
    "bg":        "#101725",   # pencere zemini
    "surface":   "#192437",   # panel / giriş alanı
    "surface2":  "#233249",   # tablo başlığı, seçili olmayan sekme
    "border":    "#394d66",
    "text":      "#e8eaed",
    "text_dim":  "#b0bed2",
    "accent":    "#52e1cd",
    "accent_dim":"#33bbaa",
    "accent_fg": "#06231f",
    "ok":        "#4ade80",
    "warn":      "#fbbf24",
    "err":       "#f87171",
    "info":      "#60a5fa",
    "sel":       "#2f6f66",
}

LIGHT = {
    "bg":        "#f2f6fb",
    "surface":   "#ffffff",
    "surface2":  "#e4edf7",
    "border":    "#bbcada",
    "text":      "#22262c",
    "text_dim":  "#52647b",
    "accent":    "#0f766e",
    "accent_dim":"#115e59",
    "accent_fg": "#ffffff",
    "ok":        "#15803d",
    "warn":      "#a16207",
    "err":       "#b91c1c",
    "info":      "#1d4ed8",
    "sel":       "#a7ded6",
}

THEMES = {"dark": DARK, "light": LIGHT}


def status_colors(mode: str) -> dict[str, QColor]:
    """İş kuyruğundaki durum renkleri; panel bunu kullanıyor."""
    c = THEMES.get(mode, DARK)
    return {
        "QUEUED": QColor(c["text_dim"]),
        "RUNNING": QColor(c["info"]),
        "DONE": QColor(c["ok"]),
        "FAILED": QColor(c["err"]),
        "CANCELLED": QColor(c["warn"]),
    }


def _palette(c: dict[str, str]) -> QPalette:
    """
    QPalette'i de ayarlıyoruz, yalnızca stil sayfasını değil.

    Stil sayfası yalnızca kendi seçtiği parçaları boyuyor; menü, araç
    ipucu, devre dışı metin ve en önemlisi `palette(mid)` gibi stil
    sayfasının içinden çağrılan renkler paletten geliyor. Palet
    ayarlanmazsa koyu temada açıklama yazıları beyaz zemin varsayımıyla
    çizilip okunmaz hale geliyor.
    """
    p = QPalette()
    bg, surface, text, dim = (QColor(c["bg"]), QColor(c["surface"]),
                              QColor(c["text"]), QColor(c["text_dim"]))
    p.setColor(QPalette.Window, bg)
    p.setColor(QPalette.WindowText, text)
    p.setColor(QPalette.Base, surface)
    p.setColor(QPalette.AlternateBase, QColor(c["surface2"]))
    p.setColor(QPalette.Text, text)
    p.setColor(QPalette.Button, QColor(c["surface2"]))
    p.setColor(QPalette.ButtonText, text)
    p.setColor(QPalette.BrightText, QColor(c["err"]))
    p.setColor(QPalette.Highlight, QColor(c["accent"]))
    p.setColor(QPalette.HighlightedText, QColor(c["accent_fg"]))
    p.setColor(QPalette.ToolTipBase, QColor(c["surface2"]))
    p.setColor(QPalette.ToolTipText, text)
    p.setColor(QPalette.PlaceholderText, dim)
    p.setColor(QPalette.Link, QColor(c["accent"]))
    p.setColor(QPalette.Mid, dim)          # açıklama yazıları bunu kullanıyor
    p.setColor(QPalette.Dark, QColor(c["border"]))
    p.setColor(QPalette.Shadow, QColor(c["border"]))
    for group in (QPalette.Disabled,):
        p.setColor(group, QPalette.Text, dim)
        p.setColor(group, QPalette.ButtonText, dim)
        p.setColor(group, QPalette.WindowText, dim)
    return p


def stylesheet(mode: str = "dark") -> str:
    c = THEMES.get(mode, DARK)
    return f"""
* {{
    font-size: 13px;
}}

QWidget {{
    background: {c['bg']};
    color: {c['text']};
}}

QToolTip {{
    background: {c['surface2']};
    color: {c['text']};
    border: 1px solid {c['border']};
    padding: 5px 7px;
}}

/* ---- sekmeler ---- */
QTabWidget::pane {{
    border: 1px solid {c['border']};
    border-radius: 6px;
    background: {c['bg']};
    top: -1px;
}}
QTabBar::tab {{
    background: transparent;
    color: {c['text_dim']};
    padding: 8px 18px;
    margin-right: 2px;
    border: 1px solid transparent;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:hover {{
    color: {c['text']};
}}
QTabBar::tab:selected {{
    color: {c['accent']};
    border-bottom: 2px solid {c['accent']};
}}

QWidget#brandBox {{ background: transparent; }}
QProgressBar#meter {{ min-height: 10px; }}
QLabel#brand {{
    font-size: 19px;
    font-weight: bold;
    color: {c['text']};
}}
QWidget#sidebar, QFrame#card {{
    background: {c['surface']};
    border: 1px solid {c['border']};
}}
QFrame#card {{ border-radius: 12px; }}
QLabel#title {{ font-size: 26px; font-weight: bold; }}
QLabel#group {{ font-size: 10px; letter-spacing: 1px; padding: 12px 4px 4px; color: {c['text_dim']}; }}
QLabel#section {{ font-size: 14px; font-weight: 600; }}
QLabel#RUNNING, QLabel#DONE, QLabel#FAILED, QLabel#QUEUED {{ font-size: 28px; font-weight: bold; }}
QLabel#RUNNING {{ color: {c['info']}; }}
QLabel#DONE {{ color: {c['accent']}; }}
QLabel#FAILED {{ color: {c['err']}; }}
QPushButton#nav {{
    text-align: left; padding: 8px 12px; background: transparent;
    border: 1px solid transparent; border-radius: 7px; font-size: 14px;
}}
QPushButton#nav:hover {{ background: {c['surface2']}; }}
QPushButton#nav:checked {{ background: {c['surface2']}; color: {c['accent']}; border-left: 3px solid {c['accent']}; }}
QListWidget {{ border: 1px solid {c['border']}; border-radius: 6px; }}
QListWidget::item {{ padding: 7px; }}
QPushButton#themeSwitch {{ margin: 2px 12px 4px 0; padding: 4px 12px; }}
QWidget#commandBar {{
    background: {c['surface']};
    border: 1px solid {c['border']};
    border-radius: 9px;
}}
QLabel {{ background: transparent; }}
QLabel#viewerTitle {{
    background: {c['surface2']};
    padding: 7px 12px;
    border-radius: 5px;
    font-weight: 600;
}}
QSplitter::handle:hover {{ background: {c['accent_dim']}; }}

/* ---- gruplar ---- */
QGroupBox {{
    border: 1px solid {c['border']};
    border-radius: 6px;
    margin-top: 14px;
    padding: 10px 10px 8px 10px;
    background: {c['surface']};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
    color: {c['accent']};
    font-weight: 600;
}}

/* ---- girişler ---- */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {c['surface']};
    color: {c['text']};
    border: 1px solid {c['border']};
    border-radius: 5px;
    padding: 5px 7px;
    selection-background-color: {c['sel']};
    selection-color: {c['text']};
    min-height: 20px;
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid {c['accent']};
}}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
    background: {c['bg']};
    color: {c['text_dim']};
}}
/* Açılır ok Fusion'a bırakılıyor: ::drop-down ya da ::down-arrow'a tek bir
   kural yazmak Qt'yi QSS çizimine düşürüyor ve ok ya kayboluyor ya da
   küçük bir kare oluyor (QSS'te border üçgeni hilesi çalışmıyor). */
QComboBox {{
    padding-right: 22px;
}}
QComboBox QAbstractItemView {{
    background: {c['surface']};
    color: {c['text']};
    border: 1px solid {c['border']};
    selection-background-color: {c['sel']};
    selection-color: {c['text']};
    outline: none;
}}
/* Spin okları da Fusion'a bırakılıyor; QComboBox'taki ile aynı neden. */

/* ---- düğmeler ---- */
QPushButton {{
    background: {c['surface2']};
    color: {c['text']};
    border: 1px solid {c['border']};
    border-radius: 5px;
    padding: 6px 14px;
    min-height: 20px;
}}
QPushButton:hover {{
    border-color: {c['accent']};
    color: {c['accent']};
}}
QPushButton:pressed {{
    background: {c['border']};
}}
QPushButton:disabled {{
    color: {c['text_dim']};
    border-color: {c['border']};
    background: {c['bg']};
}}
QPushButton#primary {{
    background: {c['accent']};
    color: {c['accent_fg']};
    border: 1px solid {c['accent']};
    font-weight: 600;
}}
QPushButton#primary:hover {{
    background: {c['accent_dim']};
    border-color: {c['accent_dim']};
    color: {c['accent_fg']};
}}
QPushButton#primary:disabled {{
    background: {c['surface2']};
    color: {c['text_dim']};
    border-color: {c['border']};
}}
/* ---- ortam bandi ---- */
/* Pencerenin ustunde duran serit. QSS'te alt-nesne secici yok, o yuzden
   icindeki QLabel ve QPushButton'lar ayri ayri hedefleniyor. */
QWidget#banner_warn {{
    background: {c['surface2']};
    border-bottom: 2px solid {c['warn']};
}}
QWidget#banner_warn QLabel {{
    color: {c['warn']};
}}
QWidget#banner_note {{
    background: {c['surface2']};
    border-bottom: 2px solid {c['accent']};
}}
QWidget#banner_note QLabel {{
    color: {c['text']};
}}

QPushButton#danger:hover {{
    border-color: {c['err']};
    color: {c['err']};
}}

QCheckBox, QRadioButton {{
    spacing: 7px;
}}
/* ---- tablolar ---- */
QTableWidget, QTableView, QTreeView, QListView {{
    background: {c['surface']};
    alternate-background-color: {c['surface2']};
    color: {c['text']};
    border: 1px solid {c['border']};
    border-radius: 5px;
    gridline-color: {c['border']};
    selection-background-color: {c['sel']};
    selection-color: {c['text']};
    outline: none;
}}
QHeaderView::section {{
    background: {c['surface2']};
    color: {c['text_dim']};
    border: none;
    border-right: 1px solid {c['border']};
    border-bottom: 1px solid {c['border']};
    padding: 6px 8px;
    font-weight: 600;
}}
QTableWidget::item {{
    padding: 3px 4px;
}}

/* ---- ilerleme ---- */
QProgressBar {{
    background: {c['surface']};
    border: 1px solid {c['border']};
    border-radius: 5px;
    text-align: center;
    color: {c['text']};
    min-height: 20px;
}}
QProgressBar::chunk {{
    background: {c['accent']};
    border-radius: 4px;
}}

/* ---- log ---- */
QPlainTextEdit#log {{
    background: {c['bg']};
    border: 1px solid {c['border']};
    color: {c['text_dim']};
}}

/* ---- ayırıcı, kaydırma ---- */
QSplitter::handle {{
    background: {c['border']};
}}
QSplitter::handle:horizontal {{ width: 3px; }}
QSplitter::handle:vertical {{ height: 3px; }}
QSplitter::handle:hover {{ background: {c['accent']}; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{
    background: transparent;
    width: 11px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {c['border']};
    border-radius: 5px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{ background: {c['text_dim']}; }}
QScrollBar:horizontal {{
    background: transparent;
    height: 11px;
    margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: {c['border']};
    border-radius: 5px;
    min-width: 28px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---- durum çubuğu, menü ---- */
QStatusBar {{
    background: {c['surface']};
    color: {c['text_dim']};
    border-top: 1px solid {c['border']};
}}
QMenuBar {{ background: {c['bg']}; color: {c['text']}; }}
QMenuBar::item:selected {{ background: {c['surface2']}; }}
QMenu {{
    background: {c['surface']};
    color: {c['text']};
    border: 1px solid {c['border']};
    padding: 4px;
}}
QMenu::item {{ padding: 6px 22px; border-radius: 4px; }}
QMenu::item:selected {{ background: {c['sel']}; }}

QLabel#hint {{ color: {c['text_dim']}; }}
QLabel#warn {{ color: {c['warn']}; }}
QLabel#error {{ color: {c['err']}; }}
"""


# QSS ile boyanamayan yerler (py3Dmol sahnesi gibi gomulu HTML) hangi
# temada olduklarini buradan ogreniyor.
_CURRENT_MODE = "dark"


def current_mode() -> str:
    return _CURRENT_MODE


def apply_theme(app, mode: str = "dark") -> None:
    """Paleti ve stil sayfasını birlikte uygula."""
    global _CURRENT_MODE

    c = THEMES.get(mode, DARK)
    _CURRENT_MODE = mode if mode in THEMES else "dark"
    app.setStyle("Fusion")      # platform teması QSS'i kısmen yok sayıyor
    app.setPalette(_palette(c))
    app.setStyleSheet(stylesheet(mode))
