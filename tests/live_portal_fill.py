"""Live check against the real iBPLS portal, inside the app's own browser.

Reproduces the split-screen case that failed for the user: a HALF-WIDTH window
on the landing page, where the portal folds its LOGIN link away inside the
hamburger menu. Verifies, in the app's real engine:

  1. the window's title bar (minimize / maximize / close) is on screen
  2. the app notices there is no form, finds the hidden LOGIN link and hops
  3. the app types the credentials into the real sign-in page
  4. the app itself KNOWS it did (the result callback survives)

Nothing is ever submitted: auto_submit=False, and the credentials are dummies
that never leave this machine. A window covers the left half of the screen
for a few seconds and closes itself. Needs network access - not part of the
normal suite.

Usage: python tests/live_portal_fill.py [landing_url] [width]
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

from app.autofill import FIND_LOGIN_JS, parse_result
from app.browser_window import BrowserWindow, place_in_slot
from app.models import LoginRecord
from app.store import Vault
from app.theme import apply_theme

apply_theme(app)

LANDING = sys.argv[1] if len(sys.argv) > 1 else "https://bpbc.ibpls.com/piatcagayan/"
WIDTH = int(sys.argv[2]) if len(sys.argv) > 2 else 960
DUMMY_USER = "zz-autofill-test"
DUMMY_PASS = "not-a-real-password-000"

STATE_JS = r"""
(function () {
  var p = document.querySelector('input[type=password]');
  var u = document.querySelector('#loginform-username, input[name="LoginForm[username]"]')
         || document.querySelector('input[type=text], input[type=email]');
  var links = Array.prototype.filter.call(document.links, function (a) {
    return /login/i.test(a.pathname);
  }).map(function (a) {
    return {href: a.pathname, text: (a.textContent || '').trim().slice(0, 20),
            visible: !!a.getClientRects().length};
  });
  return JSON.stringify({url: location.href, width: innerWidth,
                         user: u ? u.value : null, pass: p ? p.value : null,
                         links: links});
})()
"""


def js(window, script):
    """Run a script and block until the result comes back."""
    box: dict = {}
    window.view.page().runJavaScript(
        script, 0, lambda value: box.update(value=value))
    for _ in range(100):
        QTest.qWait(50)
        if "value" in box:
            return box["value"]
    return None


tmp = tempfile.mkdtemp(prefix="pl-live-")
os.environ["PORTAL_LAUNCHER_DATA_DIR"] = tmp
vault = Vault.create(os.path.join(tmp, "vault.plv"), "live-test-master-pw")
record = LoginRecord(name="LIVE TEST - nothing is submitted", link=LANDING,
                     category="BPLO", username=DUMMY_USER, password=DUMMY_PASS)
vault.add(record)

window = BrowserWindow(record, vault.get, auto_submit=False)
screen = app.primaryScreen()
available = screen.availableGeometry()
slot = QRect(available.left(), available.top(), WIDTH, available.height())
window.show()               # same order as MainWindow: show, then place
QTest.qWait(300)
place_in_slot(window, slot)
QTest.qWait(400)

geometry = window.geometry()
frame = window.frameGeometry()
print(f"slot                   : {slot.x()},{slot.y()} {slot.width()}x{slot.height()}")
print(f"title bar occupies     : y={frame.top()}..{geometry.top() - 1}")
print(f"page area              : y={geometry.top()}..{geometry.bottom()}, "
      f"{geometry.width()}px wide")
title_bar_on_screen = frame.top() >= available.top() and frame.bottom() <= available.bottom()
print(f"whole frame on screen  : {title_bar_on_screen}")

# --- what the page looks like where the user's windows failed ---------------
seen_urls: list[str] = []
landing_report = None
finder_at_landing = None
filled_at = None
start = time.time()
while time.time() - start < 60:
    QTest.qWait(250)
    raw = js(window, STATE_JS)
    if not raw:
        continue
    state = json.loads(raw)
    url = state["url"]
    if not seen_urls or seen_urls[-1] != url:
        seen_urls.append(url)
    if landing_report is None and "login" not in url:
        landing_report = state
        finder_at_landing = parse_result(js(window, FIND_LOGIN_JS))
    if state["pass"] == DUMMY_PASS and state["user"] == DUMMY_USER:
        filled_at = round(time.time() - start, 1)
        break

print("\n--- landing page, as rendered at this width ---")
if landing_report:
    print("viewport width          :", landing_report["width"])
    for link in landing_report["links"]:
        print(f"  login link {link['href']:<28} text={link['text']!r:<20} "
              f"visible={link['visible']}")
print("finder picked           :", finder_at_landing)
print("\n--- where the window went ---")
for url in seen_urls:
    print("  ", url)
hopped = any(url.rstrip("/").endswith("/login") for url in seen_urls[1:])
filled = filled_at is not None
print("hopped to the sign-in page:", hopped)
print("typed dummy credentials   :", filled, f"({filled_at}s)" if filled else "")
print("the app knows it filled   :", not window._armed and not window._submitted,
      "| status:", repr(window.statusBar().currentMessage()))

# --- proof picture: the real window, title bar included --------------------
QTest.qWait(800)
window.raise_()
window.activateWindow()
QTest.qWait(500)
shot_rect = window.frameGeometry().adjusted(-2, -2, 2, 2) & screen.geometry()
shot = app.primaryScreen().grabWindow(0, shot_rect.x(), shot_rect.y(),
                                       shot_rect.width(), shot_rect.height())
here = os.path.dirname(os.path.abspath(__file__))
out = os.path.join(here, "live-fill.png")
shot.save(out)
print("\nsaved screenshot         :", out, f"({shot.width()}x{shot.height()})")

window.close()
QTest.qWait(400)

checks = {"title bar on screen": title_bar_on_screen, "hopped": hopped,
          "filled": filled, "app aware": not window._armed}
for name, ok in checks.items():
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
ok = all(checks.values())
print("\nLIVE PORTAL FILL PASS" if ok else "\nLIVE PORTAL FILL FAIL")
sys.exit(0 if ok else 1)
