from PySide6.QtWidgets import QApplication
from core.config import Config
from ui.main_window import MainWindow
from ui import theme
import sys


def main():
    app = QApplication(sys.argv)
    # Tema pencereden ÖNCE uygulanıyor: sonra uygulanırsa pencere bir kare
    # boyunca sistem temasıyla çizilip göz kırpıyor.
    theme.apply_theme(app, Config.load().theme)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
