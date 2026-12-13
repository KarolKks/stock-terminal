import ctypes
import sys
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import QApplication

from ui.login_window import LoginWindow


def get_resource_path(relative_path: str) -> Path:
    base_path = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base_path / relative_path


def main():
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("stockterminal.desktop.app")
    except Exception:
        pass

    app = QApplication(sys.argv)

    icon_path = get_resource_path("icon.ico")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    font_path = Path(__file__).parent / "assets" / "fonts" / "Inter-Variable.ttf"
    if font_path.exists():
        font_id = QFontDatabase.addApplicationFont(str(font_path))
        if font_id != -1:
            app.setFont(QFont("Inter", 10))
        else:
            app.setFont(QFont("Segoe UI", 10))
    else:
        app.setFont(QFont("Segoe UI", 10))

    window = LoginWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()