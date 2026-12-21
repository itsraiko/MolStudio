"""
Giriş noktası.

--check ile arayüz açılmaz: ortam denetimi metin olarak basılır ve eksik
araç varsa çıkış kodu 1 olur. install.sh kurulumun sonunda bunu çağırıyor.
"""
import sys
from pathlib import Path

# Hem 'python src/main.py' ile hem de bir başlatıcı betikten çalışabilsin
# diye src/ her durumda yola ekleniyor.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.config import Config  # noqa: E402


def _cli_check() -> int:
    from core.preflight import check_all, format_text, missing

    checks = check_all(Config.load())
    print(format_text(checks))
    return 1 if missing(checks) else 0


def main():
    if "--check" in sys.argv[1:]:
        sys.exit(_cli_check())

    from PySide6.QtWidgets import QApplication

    from ui import theme
    from ui.main_window import MainWindow

    app = QApplication(sys.argv)
    # Tema pencereden ÖNCE uygulanıyor: sonra uygulanırsa pencere bir kare
    # boyunca sistem temasıyla çizilip göz kırpıyor.
    theme.apply_theme(app, Config.load().theme)
    win = MainWindow()
    from ui.preferences import Intro, settings
    if settings.value("splash", True, type=bool):
        intro = Intro(win)
    else:
        win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
