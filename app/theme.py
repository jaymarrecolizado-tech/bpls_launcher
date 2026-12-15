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

# -- palette (macOS-inspired: system blue accent, hairline borders) ----------
ACCENT = "#0A84FF"
ACCENT_HOVER = "#2A95FF"
ACCENT_PRESSED = "#0066D6"
ACCENT_DIM = "#64B5FF"  # accent-tinted text, readable on the dark base
ON_ACCENT = "#FFFFFF"   # text on accent fills

WINDOW_BG = "#1C1C1E"
SURFACE = "#2C2C2E"      # inputs, table base
SURFACE_ALT = "#242426"  # alternating rows, toolbar
SURFACE_2 = "#3A3A3C"    # buttons, menus
SURFACE_3 = "#48484A"    # pressed fill, scrollbar handle
BORDER = "#38383A"
TEXT = "#F5F5F7"
TEXT_MUTED = "#AEAEB2"
TEXT_FAINT = "#8E8E93"
SELECT_TINT = "rgba(10, 132, 255, 0.18)"

ICON_COLOR = "#E8E8EA"

FONT_STACK = "'-apple-system', 'SF Pro Text', 'Segoe UI Variable Text', 'Segoe UI', 'Helvetica Neue', Arial, sans-serif"

# Full palettes: every stylesheet placeholder is supplied from one of these.
DARK = {
    "ACCENT": ACCENT, "ACCENT_HOVER": ACCENT_HOVER, "ACCENT_PRESSED": ACCENT_PRESSED,
    "ACCENT_DIM": ACCENT_DIM, "ON_ACCENT": ON_ACCENT,
    "WINDOW_BG": WINDOW_BG, "SURFACE": SURFACE, "SURFACE_ALT": SURFACE_ALT,
    "SURFACE_2": SURFACE_2, "SURFACE_3": SURFACE_3, "BORDER": BORDER,
    "TEXT": TEXT, "TEXT_MUTED": TEXT_MUTED, "TEXT_FAINT": TEXT_FAINT,
    "SELECT_TINT": SELECT_TINT, "ICON_COLOR": ICON_COLOR,
    "HOVER_BG": "#48484A", "HOVER_BORDER": "#5A5A5E",
    "TOOLBAR_BG": "#242426", "SEGMENTED_ON": "#48484A",
    "SELECTION_BG": "#1E3A52", "SELECTION_TEXT": "#F5F5F7",
}
LIGHT = {
    "ACCENT": "#0071E3", "ACCENT_HOVER": "#0A84FF", "ACCENT_PRESSED": "#0060D0",
    "ACCENT_DIM": "#0066CC", "ON_ACCENT": "#FFFFFF",
    "WINDOW_BG": "#ECECEC", "SURFACE": "#FFFFFF", "SURFACE_ALT": "#F5F5F7",
    "SURFACE_2": "#E8E8EA", "SURFACE_3": "#DCDCE0", "BORDER": "#D8D8DC",
    "TEXT": "#1D1D1F", "TEXT_MUTED": "#6E6E73", "TEXT_FAINT": "#AEAEB2",
    "SELECT_TINT": "rgba(0, 113, 227, 0.14)", "ICON_COLOR": "#3A3A3C",
    "HOVER_BG": "#DCDEE2", "HOVER_BORDER": "#C4C4C8",
    "TOOLBAR_BG": "#F5F5F7", "SEGMENTED_ON": "#FFFFFF",
    "SELECTION_BG": "#D9EAF9", "SELECTION_TEXT": "#1D1D1F",
}

_ACTIVE = dict(DARK)


def current_palette() -> dict:
    """The palette most recently applied; icon/text colors should come from here."""
    return _ACTIVE


_THEME_TEMPLATE = string.Template("""
* { font-family: $FONT_STACK; outline: none; }

QDialog, QMainWindow, QMessageBox { background: $WINDOW_BG; }
QDialog { border-radius: 12px; }

QLabel { color: $TEXT; background: transparent; }
QLabel#heading { font-size: 19px; font-weight: 700; }
QLabel#muted { color: $TEXT_MUTED; font-size: 12px; }
QLabel#tinyhint { color: $TEXT_FAINT; font-size: 11px; }

QLineEdit, QPlainTextEdit, QComboBox, QSpinBox {
    background: $SURFACE;
    border: 1px solid $BORDER;
    border-radius: 8px;
    padding: 6px 10px;
    color: $TEXT;
    selection-background-color: $ACCENT;
    selection-color: $ON_ACCENT;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: $ACCENT; }
QLineEdit:disabled, QComboBox:disabled { color: $TEXT_FAINT; }
QLineEdit:hover, QComboBox:hover { border-color: $HOVER_BORDER; }

QPushButton {
    background: $SURFACE_2;
    border: 1px solid $BORDER;
    border-radius: 8px;
    padding: 6px 16px;
    color: $TEXT;
    font-weight: 500;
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
    background: $TOOLBAR_BG;
    border: 0;
    border-bottom: 1px solid $BORDER;
    padding: 6px 10px;
    spacing: 4px;
}
QToolButton {
    background: transparent;
    border: 0;
    border-radius: 7px;
    padding: 5px 10px;
    color: $TEXT_MUTED;
    font-weight: 500;
}
QToolButton:hover { background: $SURFACE_2; color: $TEXT; }
QToolButton:pressed { background: $SURFACE_3; color: $TEXT; }
QToolButton:disabled { color: $TEXT_FAINT; }
QToolButton#loginBtn {
    background: $SURFACE;
    border: 1px solid $BORDER;
    border-radius: 15px;
    padding: 5px 14px;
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
    selection-background-color: $SELECTION_BG;
    selection-color: $SELECTION_TEXT;
}
QTableView::item { padding: 10px 12px; border: 0; }
QTableView::item:hover { background: $HOVER_BG; }
QTableView::item:selected { background: $SELECTION_BG; color: $SELECTION_TEXT; }
QTableView::indicator, QCheckBox::indicator {
    width: 16px; height: 16px;
    border: 1px solid $BORDER; border-radius: 5px;
    background: $SURFACE;
}
QTableView::indicator:hover, QCheckBox::indicator:hover { border-color: $ACCENT; }
QTableView::indicator:checked, QCheckBox::indicator:checked {
    background: $ACCENT; border-color: $ACCENT;
    image: url($CHECK_IMAGE);
}

QHeaderView { background: transparent; }
QHeaderView::section {
    background: transparent;
    color: $TEXT_FAINT;
    border: 0;
    border-bottom: 1px solid $BORDER;
    padding: 8px 12px;
    font-weight: 600;
    font-size: 11px;
}

QMenu {
    background: $SURFACE_2;
    border: 1px solid $BORDER;
    border-radius: 12px;
    padding: 6px;
}
QMenu::item { padding: 6px 26px 6px 12px; border-radius: 6px; color: $TEXT; }
QMenu::item:selected { background: $ACCENT; color: $ON_ACCENT; }
QMenu::separator { height: 1px; background: $BORDER; margin: 6px 4px; }

QComboBox QAbstractItemView {
    background: $SURFACE_2;
    border: 1px solid $BORDER;
    border-radius: 10px;
    padding: 5px;
    color: $TEXT;
    selection-background-color: $SURFACE_3;
    selection-color: $TEXT;
}

QStatusBar { background: transparent; color: $TEXT_MUTED; border-top: 1px solid $BORDER; font-size: 12px; }
QStatusBar::item { border: 0; }

QScrollBar:vertical { background: transparent; width: 9px; margin: 2px; }
QScrollBar::handle:vertical { background: $SURFACE_3; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: $HOVER_BORDER; }
QScrollBar:horizontal { background: transparent; height: 9px; margin: 2px; }
QScrollBar::handle:horizontal { background: $SURFACE_3; border-radius: 4px; min-width: 30px; }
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
    border-radius: 8px;
}

/* Segmented control (Settings theme picker) */
QWidget#segmentedBar {
    background: $SURFACE_ALT;
    border: 1px solid $BORDER;
    border-radius: 9px;
}
QToolButton[segmented="true"] {
    background: transparent;
    border: 0;
    border-radius: 7px;
    padding: 4px 18px;
    color: $TEXT_MUTED;
    font-weight: 500;
}
QToolButton[segmented="true"]:hover { color: $TEXT; }
QToolButton[segmented="true"]:checked { background: $SEGMENTED_ON; color: $TEXT; }
""")


@lru_cache(maxsize=1)
def _checkbox_image() -> str:
    """Dark checkmark PNG for the ticked indicator (drawn on the accent fill)."""
    directory = os.path.join(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.TempLocation),
        "portal-launcher")
    path = os.path.join(directory, "checkbox-checked-v2.png")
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
    palette.setColor(QPalette.ColorRole.Highlight, QColor(pal["SELECTION_BG"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(pal["SELECTION_TEXT"]))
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
