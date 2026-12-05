"""Diagnostic: what actually happens inside the app's browser on a live page.

Prints, with timestamps, every load signal and every step of the hop-and-fill
flow, then evaluates the two injected scripts with their errors captured.
Nothing is submitted (auto_submit=False) and the credentials are dummies.

Usage: python tests/diag_live.py [url] [width]
"""
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
app = QApplication(sys.argv)

from app import autofill, browser_window
from app.models import LoginRecord
from app.store import Vault

URL = sys.argv[1] if len(sys.argv) > 1 else "https://bpbc.ibpls.com/piatcagayan/"
WIDTH = int(sys.argv[2]) if len(sys.argv) > 2 else 960
T0 = time.time()


def log(*parts) -> None:
    print(f"[{time.time() - T0:6.2f}s]", *parts, flush=True)


tmp = tempfile.mkdtemp(prefix="pl-diag-")
os.environ["PORTAL_LAUNCHER_DATA_DIR"] = tmp
vault = Vault.create(os.path.join(tmp, "vault.plv"), "diag-master-pw")
record = LoginRecord(name="DIAG - nothing is submitted", link=URL, category="BPLO",
                     username="zz-diag", password="not-a-real-password-000")
vault.add(record)

window = browser_window.BrowserWindow(record, vault.get, auto_submit=False)
page = window.view.page()
page.loadStarted.connect(lambda: log("signal loadStarted"))
page.loadProgress.connect(lambda v: log(f"signal loadProgress {v}") if v % 10 == 0 else None)
page.loadFinished.connect(lambda ok: log(f"signal loadFinished ok={ok}"))

for name in ("_look_at_page", "_on_fill_result", "_on_login_link"):
    original = getattr(window, name)

    def traced(*args, _name=name, _original=original):
        if _name == "_look_at_page":
            log(f"flow {_name} pass={window._passes}")
        else:
            log(f"flow {_name} ->", args[0])
        return _original(*args)

    setattr(window, name, traced)


def evaluate(label: str, script: str) -> None:
    """Run a script with errors captured instead of silently lost."""
    wrapped = ("(function () { try { return {ok: true, result: (" + script + ")}; } "
               "catch (e) { return {ok: false, error: String(e), stack: String(e.stack)}; } })()")
    box: dict = {}
    page.runJavaScript(wrapped, 0, lambda value: box.update(value=value))
    for _ in range(200):
        QTest.qWait(50)
        if "value" in box:
            break
    value = box.get("value", "<no callback within 10s>")
    log(f"eval  {label}: {json.dumps(value, default=str)[:1500]}")


available = app.primaryScreen().availableGeometry()
window.show()
QTest.qWait(300)
window.setGeometry(QRect(available.left(), available.top(), WIDTH, 700))
window.showNormal()

# Let the page settle for a while without touching it.
for _ in range(80):
    QTest.qWait(250)

evaluate("location", "location.href")
evaluate("readyState", "document.readyState")
evaluate("FIND_LOGIN_JS", autofill.FIND_LOGIN_JS)
evaluate("AUTOFILL", autofill.build_autofill_script(
    record.username, record.password, host="bpbc.ibpls.com", auto_submit=False))
evaluate("password inputs", "document.querySelectorAll('input[type=password]').length")
evaluate("title", "document.title")

window.close()
QTest.qWait(300)
