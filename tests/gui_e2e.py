"""End-to-end GUI tests on the app's real browser engine.

Every scenario drives a real BrowserWindow and checks two things: what the
PAGE ended up showing, and what the APP learned about it. The second half is
what the first version of this test missed - a page can be filled while the
app itself is blind to the result (this PySide6 build hands objects back from
runJavaScript as ''), and then the landing-page hop never happens.

Windows flash on screen while this runs. No network needed: the "other site"
case uses a throwaway local web server.

Usage: python tests/gui_e2e.py
"""
import functools
import os
import sys
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
app = QApplication(sys.argv)

from app.autofill import parse_result
from app.browser_window import BrowserWindow
from app.models import LoginRecord
from app.store import Vault

here = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp(prefix="pl-e2e-")
os.environ["PORTAL_LAUNCHER_DATA_DIR"] = tmp
vault = Vault.create(os.path.join(tmp, "vault.plv"), "test-master-pw")


def page_url(name: str) -> str:
    return "file:///" + os.path.join(here, name).replace("\\", "/")


# -- throwaway web server: two different host names for the same machine ----
class Handler(SimpleHTTPRequestHandler):
    other_port = 0

    def log_message(self, *args):  # keep the test output clean
        pass

    def do_GET(self):
        if self.path.startswith("/redirect"):
            # "The saved link's site" sends the browser to another site.
            self.send_response(302)
            self.send_header("Location",
                             f"http://localhost:{self.other_port}/login_page.html")
            self.end_headers()
            return
        if self.path == "/favicon.ico":  # browsers ask; spare the 404 noise
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()


server = ThreadingHTTPServer(
    ("127.0.0.1", 0), functools.partial(Handler, directory=here))
Handler.other_port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
PORT = Handler.other_port


def js(window, script: str, timeout_s: float = 5.0):
    """Run a script and block until its result comes back."""
    box: dict = {}
    window.view.page().runJavaScript(script, 0, lambda value: box.update(value=value))
    deadline = time.time() + timeout_s
    while not box and time.time() < deadline:
        QTest.qWait(50)
    return box.get("value")


STATE_JS = """JSON.stringify({
  url: location.href,
  user: (document.getElementById('user') || {}).value || '',
  pass: (document.getElementById('pass') || {}).value || '',
  cur: (document.getElementById('current') || {}).value || '',
  new: (document.getElementById('new') || {}).value || '',
  out: (document.getElementById('out') || {}).textContent || '',
  submits: window.submits || 0})"""


def state_of(window) -> dict:
    # Mid-navigation the page reports nothing; an empty dict means "ask again".
    return parse_result(js(window, STATE_JS))


def wait_until(window, predicate, timeout_s: float = 20.0) -> dict:
    deadline = time.time() + timeout_s
    state: dict = {}
    while time.time() < deadline:
        state = state_of(window)
        if state and predicate(state):
            break
        QTest.qWait(100)
    return state


def open_window(link: str, username="juan.delacruz", password="s3cret!",
                category="BPLO") -> BrowserWindow:
    record = LoginRecord(name="Test Portal", link=link, category=category,
                         username=username, password=password)
    vault.add(record)
    window = BrowserWindow(record, vault.get)
    window.resize(960, 700)  # half-screen width: nav menus are collapsed here
    window.show()
    return window


def signed_in(state: dict) -> bool:
    return state.get("out", "").startswith("signed-in:juan.delacruz")


results: list[tuple[str, bool, str]] = []


def check(scenario: str, name: str, ok: bool, detail="") -> None:
    results.append((f"{scenario}: {name}", bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {scenario}: {name}"
          + (f"   <- {detail}" if not ok else ""), flush=True)


def close(window) -> None:
    window.close()
    QTest.qWait(300)


# 1 -- a plain sign-in page ---------------------------------------------------
print("1. sign-in page: type both fields, press Log in")
w = open_window(page_url("login_page.html"))
s = wait_until(w, signed_in)
check("sign-in", "page shows the form was submitted", signed_in(s), str(s))
check("sign-in", "the app knows it pressed sign-in", w._submitted and not w._armed,
      f"submitted={w._submitted} armed={w._armed} status={w.statusBar().currentMessage()!r}")
check("sign-in", "status bar says what it did",
      "pressed sign-in" in w.statusBar().currentMessage(),
      repr(w.statusBar().currentMessage()))
close(w)

# 2 -- landing page whose LOGIN link is hidden in a collapsed menu -----------
# Over a real web server (so the same-site rule is checked with a real host
# name) and as a plain local file.
for label, landing in (("http", f"http://127.0.0.1:{PORT}/landing_page.html"),
                       ("file", page_url("landing_page.html"))):
    print(f"2. landing page with LOGIN hidden in the hamburger menu ({label})")
    w = open_window(landing)
    s = wait_until(w, signed_in)
    check("landing", f"[{label}] followed the hidden LOGIN link",
          str(s.get("url", "")).endswith("/login_page.html"), str(s.get("url")))
    check("landing", f"[{label}] then signed in", signed_in(s), str(s))
    check("landing", f"[{label}] the app knows it", w._submitted and not w._armed,
          f"submitted={w._submitted} armed={w._armed} "
          f"status={w.statusBar().currentMessage()!r}")
    close(w)

# 3 -- a rejected sign-in must never be retried ------------------------------
print("3. rejected sign-in: one attempt only (no lockout loop)")
w = open_window(page_url("login_fails_page.html"))
wait_until(w, lambda s: s.get("submits", 0) >= 1)
QTest.qWait(5000)  # long enough for any unwanted retry to show up
s = state_of(w)
check("rejected", "exactly one sign-in attempt", s.get("submits") == 1,
      f"submits={s.get('submits')}")
check("rejected", "password was not typed again", s.get("pass") == "", repr(s.get("pass")))
check("rejected", "autofill switched off afterwards", w._submitted and not w._armed,
      f"submitted={w._submitted} armed={w._armed}")
close(w)

# 4 -- no saved credentials: say so, type nothing ----------------------------
print("4. no saved credentials")
w = open_window(page_url("login_page.html"), username="", password="")
QTest.qWait(2500)
s = state_of(w)
check("no creds", "nothing typed", not s.get("user") and not s.get("pass"), str(s))
check("no creds", "form not submitted", s.get("submits", 0) == 0, str(s))
check("no creds", "status bar explains why",
      "No saved username or password" in w.statusBar().currentMessage(),
      repr(w.statusBar().currentMessage()))
close(w)

# 5 -- sent to another site: credentials must never be typed ----------------
print("5. saved link redirects to a DIFFERENT site")
w = open_window(f"http://127.0.0.1:{PORT}/redirect")
wait_until(w, lambda s: "localhost" in str(s.get("url", "")))
QTest.qWait(3000)
s = state_of(w)
check("other site", "arrived on the other site", "localhost" in str(s.get("url")), str(s))
check("other site", "nothing typed there", not s.get("user") and not s.get("pass"), str(s))
check("other site", "nothing submitted", s.get("submits", 0) == 0, str(s))
check("other site", "status bar says why",
      "nothing was typed" in w.statusBar().currentMessage(),
      repr(w.statusBar().currentMessage()))
close(w)

# 6 -- control for 5: the saved link's own site IS filled --------------------
print("6. control: same sign-in page on the saved link's own site")
w = open_window(f"http://127.0.0.1:{PORT}/login_page.html")
s = wait_until(w, signed_in)
check("same site", "typed and signed in", signed_in(s), str(s))
close(w)

# 7 -- reset and several-password screens are left alone ---------------------
print("7. password-reset screen")
w = open_window(page_url("password_reset_page.html"))
QTest.qWait(2500)
s = state_of(w)
check("reset", "untouched", not s.get("user") and not s.get("pass")
      and s.get("submits", 0) == 0, str(s))
close(w)

print("8. screen with several password boxes (current / new / confirm)")
w = open_window(page_url("update_secret_page.html"))
QTest.qWait(2500)
s = state_of(w)
check("multi-password", "untouched", not s.get("cur") and not s.get("new")
      and s.get("pass", "") == "" and s.get("submits", 0) == 0, str(s))
close(w)

# -- the contract everything above rests on -----------------------------------
print("9. script results reach Python")
from app.autofill import build_autofill_script

w = open_window(page_url("login_page.html"), username="", password="")
QTest.qWait(1500)
for label, value in (("JSON text", js(w, "JSON.stringify({ok: true, n: 2})")),
                     ("string", js(w, "'abc'")),
                     ("number", js(w, "1 + 1"))):
    check("results", f"{label} survives runJavaScript", bool(value), repr(value))
check("results", "build_autofill_script reports as JSON text",
      build_autofill_script("u", "p").startswith("JSON.stringify("))
close(w)

server.shutdown()
failed = [name for name, ok, _ in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
print("GUI E2E PASS" if not failed else "GUI E2E FAIL: " + "; ".join(failed))
sys.exit(1 if failed else 0)
