"""Diagnostic: which runJavaScript result types actually come back to Python.

The fill-and-hop flow depends on the injected script returning an OBJECT. If
QtWebEngine/PySide delivers that as an empty string, every check silently
fails while the page itself looks perfectly fine.

Usage: python tests/diag_js.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QUrl, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
app = QApplication(sys.argv)

import PySide6
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView

print("PySide6", PySide6.__version__)

tmp = tempfile.mkdtemp(prefix="pl-js-")
os.environ["PORTAL_LAUNCHER_DATA_DIR"] = tmp

PROBES = [
    ("number", "1 + 1"),
    ("string", "'abc'"),
    ("bool", "true"),
    ("object", "({a: 1, b: 'x'})"),
    ("object iife", "(function () { return {found: false, n: 2}; })()"),
    ("array", "[1, 2, 3]"),
    ("json text", "JSON.stringify({a: 1})"),
    ("location.href", "location.href"),
    ("null", "null"),
]

PAGES = [
    ("about:blank", QUrl("about:blank")),
    ("local file", QUrl.fromLocalFile(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "login_page.html"))),
    ("live portal", QUrl("https://bpbc.ibpls.com/piatcagayan/")),
]


def evaluate(page, script):
    box: dict = {}
    page.runJavaScript(script, 0, lambda value: box.update(value=value))
    for _ in range(200):
        QTest.qWait(50)
        if "value" in box:
            break
    return box.get("value", "<no callback within 10s>")


for label, url in PAGES:
    profile = QWebEngineProfile(os.path.join(tmp, label.replace(" ", "-"))[:40])
    profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
    view = QWebEngineView()
    page = QWebEnginePage(profile, view)
    view.setPage(page)
    done: dict = {}
    page.loadFinished.connect(lambda ok: done.update(ok=ok))
    view.load(url)
    view.resize(960, 700)
    view.show()
    for _ in range(240):
        QTest.qWait(50)
        if "ok" in done:
            break
    QTest.qWait(1500)
    print(f"\n=== {label}  (loadFinished ok={done.get('ok')}) ===")
    for name, script in PROBES:
        value = evaluate(page, script)
        print(f"  {name:<14} -> {type(value).__name__:<5} {value!r}")
    view.close()
    QTest.qWait(300)

sys.exit(0)
