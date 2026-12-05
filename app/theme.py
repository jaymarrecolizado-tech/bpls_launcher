"""Look and feel: Fusion style + dark/light palettes, stylesheet, and icons.

One accent color (emerald - reads as "connected / go") carries the whole UI;
surfaces and text hierarchy come from the active palette (dark by default,
light selectable in Settings). Icons are small stroke SVGs rendered at
runtime, so there are no binary assets.
"""
from __future__ import annotations

import os
import string
from functools import lru_cache

from PySide6.QtCore import QByteArray, QStandardPaths, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPalette
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

# -- palette -----------------------------------------------------------
ACCENT = "#3FB68B"
ACCENT_HOVER = "#4CC79A"
ACCENT_PRESSED = "#349E79"
ACCENT_DIM = "#7CC7A8"  # accent-tinted text (links), readable on the dark base
ON_ACCENT = "#0E1412"   # text on accent fills

WINDOW_BG = "#15171C"
SURFACE = "#1B1E24"      # inputs, table base
SURFACE_ALT = "#191C22"  # alternating rows
SURFACE_2 = "#23272F"    # buttons, menus, hover fill
SURFACE_3 = "#2A2F39"    # pressed fill, scrollbar handle
BORDER = "#2A2F39"
TEXT = "#E7EAEE"
TEXT_MUTED = "#9AA3B2"
TEXT_FAINT = "#6B7280"
SELECT_TINT = "rgba(63, 182, 139, 0.16)"

ICON_COLOR = "#C4CAD3"

FONT_STACK = "'Segoe UI Variable Text', 'Segoe UI', 'Helvetica Neue', Arial, sans-serif"

# Full palettes: every stylesheet placeholder is supplied from one of these.
DARK = {
    "ACCENT": ACCENT, "ACCENT_HOVER": ACCENT_HOVER, "ACCENT_PRESSED": ACCENT_PRESSED,
    "ACCENT_DIM": ACCENT_DIM, "ON_ACCENT": ON_ACCENT,
    "WINDOW_BG": WINDOW_BG, "SURFACE": SURFACE, "SURFACE_ALT": SURFACE_ALT,
    "SURFACE_2": SURFACE_2, "SURFACE_3": SURFACE_3, "BORDER": BORDER,
    "TEXT": TEXT, "TEXT_MUTED": TEXT_MUTED, "TEXT_FAINT": TEXT_FAINT,
    "SELECT_TINT": SELECT_TINT, "ICON_COLOR": ICON_COLOR,
    "HOVER_BG": "#2E333D", "HOVER_BORDER": "#39404D",
}
LIGHT = {
    "ACCENT": ACCENT, "ACCENT_HOVER": "#35A67C", "ACCENT_PRESSED": "#2C8F69",
    "ACCENT_DIM": "#177245", "ON_ACCENT": ON_ACCENT,
    "WINDOW_BG": "#F3F4F6", "SURFACE": "#FFFFFF", "SURFACE_ALT": "#ECEEF1",
    "SURFACE_2": "#E5E8ED", "SURFACE_3": "#D3D9E1", "BORDER": "#D3D8DF",
    "TEXT": "#171A1F", "TEXT_MUTED": "#5B6472", "TEXT_FAINT": "#8A93A3",
    "SELECT_TINT": "rgba(63, 182, 139, 0.20)", "ICON_COLOR": "#3C4450",
    "HOVER_BG": "#D8DEE6", "HOVER_BORDER": "#AEB9C6",
}

_ACTIVE = dict(DARK)


def current_palette() -> dict:
    """The palette most recently applied; icon/text colors should come from here."""
    return _ACTIVE


_THEME_TEMPLATE = string.Template("""
* { font-family: $FONT_STACK; outline: none; }

QDialog, QMainWindow, QMessageBox { background: $WINDOW_BG; }

QLabel { color: $TEXT; background: transparent; }
QLabel#heading { font-size: 17px; font-weight: 600; }
QLabel#muted { color: $TEXT_MUTED; }
QLabel#tinyhint { color: $TEXT_FAINT; font-size: 11px; }

QLineEdit, QPlainTextEdit, QComboBox {
    background: $SURFACE;
    border: 1px solid $BORDER;
    border-radius: 8px;
    padding: 6px 10px;
    color: $TEXT;
    selection-background-color: $ACCENT;
    selection-color: $ON_ACCENT;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border-color: $ACCENT; }
QLineEdit:disabled, QComboBox:disabled { color: $TEXT_FAINT; }
QLineEdit:hover, QComboBox:hover { border-color: $HOVER_BORDER; }

QPushButton {
    background: $SURFACE_2;
    border: 1px solid $BORDER;
    border-radius: 8px;
    padding: 6px 14px;
    color: $TEXT;
}
QPushButton:hover { background: $HOVER_BG; border-color: $HOVER_BORDER; }
QPushButton:pressed { background: $SURFACE_3; }
QPushButton:disabled { color: $TEXT_FAINT; background: $SURFACE; border-color: $BORDER; }
QPushButton[variant="primary"] {
    background: $ACCENT;
    border: 1px solid $ACCENT;
    color: $ON_ACCENT;
    font-weight: 600;
}
QPushButton[variant="primary"]:hover { background: $ACCENT_HOVER; border-color: $ACCENT_HOVER; }
QPushButton[variant="primary"]:pressed { background: $ACCENT_PRESSED; }
QPushButton[variant="primary"]:disabled { background: $SURFACE_3; color: $TEXT_FAINT; border-color: $BORDER; }
QPushButton[variant="ghost"] {
    background: transparent;
    border-color: transparent;
    color: $TEXT_MUTED;
}
QPushButton[variant="ghost"]:hover { background: $SURFACE_2; color: $TEXT; }

QToolBar {
    background: $WINDOW_BG;
    border: 0;
    border-bottom: 1px solid $BORDER;
    padding: 5px 8px;
    spacing: 2px;
}
QToolButton {
    background: transparent;
    border: 0;
    border-radius: 8px;
    padding: 6px 10px;
    color: $TEXT_MUTED;
    font-weight: 500;
}
QToolButton:hover { background: $SURFACE_2; color: $TEXT; }
QToolButton:pressed { background: $SURFACE_3; color: $TEXT; }
QToolButton:disabled { color: $TEXT_FAINT; }
QToolButton#loginBtn {
    background: $SURFACE_2;
    border: 1px solid $BORDER;
    border-radius: 13px;
    padding: 4px 14px;
    color: $TEXT;
    font-weight: 500;
}
QToolButton#loginBtn:hover { background: $HOVER_BG; border-color: $ACCENT; color: $ACCENT_DIM; }
QToolButton#loginBtn:pressed { background: $SURFACE_3; }

QTableView {
    background: transparent;
    alternate-background-color: $SURFACE_ALT;
    border: 0;
    color: $TEXT;
}
QTableView::item { padding: 8px 12px; border: 0; }
QTableView::item:selected { background: $SELECT_TINT; color: $TEXT; }
QTableView::indicator {
    width: 15px; height: 15px;
    border: 1px solid $BORDER; border-radius: 4px;
    background: $SURFACE;
}
QTableView::indicator:hover { border-color: $ACCENT; }
QTableView::indicator:checked {
    background: $ACCENT; border-color: $ACCENT;
    image: url($CHECK_IMAGE);
}

QHeaderView { background: transparent; }
QHeaderView::section {
    background: transparent;
    color: $TEXT_MUTED;
    border: 0;
    border-bottom: 1px solid $BORDER;
    padding: 8px 12px;
    font-weight: 600;
    font-size: 11px;
}

QMenu {
    background: $SURFACE_2;
    border: 1px solid $BORDER;
    border-radius: 10px;
    padding: 6px;
}
QMenu::item { padding: 6px 26px 6px 12px; border-radius: 6px; color: $TEXT; }
QMenu::item:selected { background: $SURFACE_3; }
QMenu::separator { height: 1px; background: $BORDER; margin: 6px 4px; }

QComboBox QAbstractItemView {
    background: $SURFACE_2;
    border: 1px solid $BORDER;
    border-radius: 8px;
    padding: 4px;
    color: $TEXT;
    selection-background-color: $SURFACE_3;
    selection-color: $TEXT;
}

QStatusBar { background: transparent; color: $TEXT_MUTED; border-top: 1px solid $BORDER; }
QStatusBar::item { border: 0; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $SURFACE_3; border-radius: 5px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: $HOVER_BORDER; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $SURFACE_3; border-radius: 5px; min-width: 30px; }
QScrollBar::handle:horizontal:hover { background: $HOVER_BORDER; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QProgressBar#browserProgress {
    background: transparent;
    border: 0;
    max-height: 3px;
}
QProgressBar#browserProgress::chunk { background: $ACCENT; }

QToolTip {
    background: $SURFACE_2;
    color: $TEXT;
    border: 1px solid $BORDER;
    padding: 4px 8px;
    border-radius: 6px;
}
""")


@lru_cache(maxsize=1)
def _checkbox_image() -> str:
    """Dark checkmark PNG for the ticked indicator (drawn on the accent fill)."""
    directory = os.path.join(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.TempLocation),
        "portal-launcher")
    path = os.path.join(directory, "checkbox-checked.png")
    try:
        os.makedirs(directory, exist_ok=True)
        if not os.path.exists(path):
            pixmap = QPixmap(15, 15)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            pen = QPen(QColor(ON_ACCENT))
            pen.setWidth(2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawLine(3, 8, 6, 11)
            painter.drawLine(6, 11, 12, 4)
            painter.end()
            pixmap.save(path, "PNG")
    except OSError:
        pass
    return path.replace("\\", "/")


def build_stylesheet(palette: dict) -> str:
    return _THEME_TEMPLATE.substitute(
        FONT_STACK=FONT_STACK, CHECK_IMAGE=_checkbox_image(), **palette)


STYLESHEET = build_stylesheet(DARK)


def apply_theme(app: QApplication, mode: str = "dark") -> None:
    """Switch the whole application to the Portal Launcher look ("dark" or "light")."""
    global _ACTIVE
    pal = LIGHT if str(mode).lower() == "light" else DARK
    _ACTIVE = dict(pal)
    app.setStyle("Fusion")
    font = app.font()
    font.setPointSize(10)
    app.setFont(font)

    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(pal["WINDOW_BG"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(pal["TEXT"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(pal["SURFACE"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(pal["SURFACE_ALT"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(pal["TEXT"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(pal["SURFACE"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(pal["TEXT"]))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(pal["TEXT_FAINT"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(pal["ACCENT"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(pal["ON_ACCENT"]))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText,
                 QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(pal["TEXT_FAINT"]))
    app.setPalette(palette)
    app.setStyleSheet(build_stylesheet(pal))


# -- icons ---------------------------------------------------------------
# Stroke SVG paths on a 24x24 grid, one consistent 1.7px line weight.
_PATHS: dict[str, str] = {
    "add": '<path d="M12 5v14M5 12h14"/>',
    "connect": '<circle cx="12" cy="12" r="9"/><path d="M8 12h7M12 9l3 3-3 3"/>',
    "edit": '<path d="M4 20l1.2-4.2L16.5 4.5a1.8 1.8 0 0 1 2.6 0l.4.4a1.8 1.8 0 0 1 0 2.6L8.2 18.8 4 20z"/>',
    "delete": '<path d="M4 7h16M9 7V4.5h6V7M6.5 7l.9 12.5h9.2L17.5 7M10 11v5.5M14 11v5.5"/>',
    "import": '<path d="M12 3v9.5M8.5 9.5L12 13l3.5-3.5M4.5 15.5v3a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5v-3"/>',
    "export": '<path d="M12 13V3.5M8.5 7L12 3.5 15.5 7M4.5 15.5v3a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5v-3"/>',
    "template": '<path d="M6.5 3.5h7l4 4v13h-11z"/><path d="M13.5 3.5v4h4M9.5 12.5h5M9.5 16h5"/>',
    "lock": '<rect x="5.5" y="10.5" width="13" height="9" rx="2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
    "grid": '<rect x="3.5" y="3.5" width="7.5" height="8" rx="1.2"/><rect x="13" y="3.5" width="7.5" height="8" rx="1.2"/><rect x="3.5" y="14.5" width="17" height="5.5" rx="1.2"/>',
    "key": '<circle cx="8" cy="12" r="3.6"/><path d="M11.6 12H20M17 12v3M20 12v2.2"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
}


def _render_svg(svg: str, size: int) -> QIcon:
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


@lru_cache(maxsize=None)
def icon(name: str, color: str = ICON_COLOR, size: int = 96) -> QIcon:
    body = _PATHS[name]
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="1.7" stroke-linecap="round" '
        f'stroke-linejoin="round">{body}</svg>'
    )
    return _render_svg(svg, size)


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    """Window / taskbar icon: the key mark on an accent tile."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        f'<rect width="64" height="64" rx="14" fill="{ACCENT}"/>'
        '<g fill="none" stroke="#0E1412" stroke-width="3.4" stroke-linecap="round" '
        'stroke-linejoin="round">'
        '<circle cx="26" cy="34" r="7.5"/><path d="M33.5 34H52M46 34v6M52 34v4.4"/>'
        '</g></svg>'
    )
    return _render_svg(svg, 256)
