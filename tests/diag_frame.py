"""Diagnostic: where does the title bar really end up in split-screen placement?

Places a BrowserWindow the way MainWindow._launch_selected does (show first,
then place) and photographs the top strip of the screen, so the title bar -
and its minimize / maximize / close buttons - is seen as the user sees it,
not as Qt reports it. The page is magenta so it cannot be mistaken for a
light title bar.

Usage: python tests/diag_frame.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
app = QApplication(sys.argv)

from app.browser_window import BrowserWindow
from app.models import LoginRecord
from app.theme import apply_theme

apply_theme(app)  # same look as the real app

tmp = tempfile.mkdtemp(prefix="pl-frame-")
os.environ["PORTAL_LAUNCHER_DATA_DIR"] = tmp
here = os.path.dirname(os.path.abspath(__file__))
MAGENTA = "data:text/html,<body style='margin:0;background:%23ff00ff'></body>"

screen = app.primaryScreen()
available = screen.availableGeometry()
half = QRect(available.left(), available.top(), available.width() // 2, 700)
print("screen", screen.geometry(), "| available", available)


def settle(ms: int = 900) -> None:
    for _ in range(ms // 50):
        QTest.qWait(50)


def margins_of(window):
    handle = window.windowHandle()
    return handle.frameMargins() if handle is not None else None


def report(window, label: str, rect: QRect) -> None:
    g, f, m = window.geometry(), window.frameGeometry(), margins_of(window)
    print(label)
    print(f"   margins left={m.left()} top={m.top()} right={m.right()} bottom={m.bottom()}")
    print(f"   client   {g.x():>4},{g.y():<4} {g.width()}x{g.height()}")
    print(f"   frame    {f.x():>4},{f.y():<4} {f.width()}x{f.height()}"
          f"   -> bottom edge y={f.bottom() + 1}, slot ends y={rect.bottom() + 1}")
    inside = f.top() >= rect.top() and f.bottom() <= rect.bottom()
    print(f"   whole frame on screen and inside its slot: {inside}")


def shoot(name: str, width: int) -> None:
    strip = QRect(0, 0, width, 46) & screen.geometry()
    app.primaryScreen().grabWindow(0, strip.x(), strip.y(), strip.width(), strip.height()).save(
        os.path.join(here, name))
    print("   saved", name)


def open_window():
    record = LoginRecord(name="Title bar test", link=MAGENTA, category="Level 2 Support")
    window = BrowserWindow(record, lambda _id: None)
    window.show()  # exactly what MainWindow._spawn does
    return window


# A - what the app does today: place immediately after show()
a = open_window()
print("margins straight after show():", margins_of(a))
a.setGeometry(half)
a.showNormal()
settle()
report(a, "A) app today - setGeometry(slot)", half)
shoot("frame-a.png", half.width())
a.close()
settle(300)

# B - client shrunk by the measured frame margins so the FRAME fits the slot
b = open_window()
m = margins_of(b)
fitted = QRect(half.x() + m.left(), half.y() + m.top(),
               half.width() - m.left() - m.right(),
               half.height() - m.top() - m.bottom())
b.setGeometry(fitted)
b.showNormal()
settle()
report(b, "B) client shrunk by the frame margins", half)
shoot("frame-b.png", half.width())
b.close()
settle(300)
sys.exit(0)
