"""Portal Launcher - a local login launcher for government portals.

Runs identically on Windows and macOS. Everything stays on this machine:
the encrypted vault file and one private browser profile per login.
"""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication


def main() -> int:
    # QtWebEngine requires shared OpenGL contexts, set before QApplication exists.
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    app = QApplication(sys.argv)
    app.setApplicationName("Portal Launcher")
    app.setOrganizationName("jayre-local")

    from PySide6.QtCore import QSettings

    from app.theme import app_icon, apply_theme

    app.setWindowIcon(app_icon())
    apply_theme(app, QSettings().value("theme", "dark"))

    from app.main_window import run_app
    return run_app(app)


if __name__ == "__main__":
    raise SystemExit(main())
