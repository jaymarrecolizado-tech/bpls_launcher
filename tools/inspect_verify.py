"""Probe the iBPLS sign-in page: what do its buttons do, and what is VERIFY?

Read-only apart from clicking VERIFY with EMPTY fields: nothing is typed and
no sign-in is attempted.

Usage: python tools/inspect_verify.py [login_url]
"""
import json
import os
import sys
from datetime import datetime

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "https://bpbc.ibpls.com/piatcagayan/login"
here = os.path.dirname(os.path.abspath(__file__))
out = os.path.join(os.path.dirname(here), "probes",
                   "verify-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
os.makedirs(out, exist_ok=True)

BUTTONS_JS = """() => Array.from(document.querySelectorAll('form button, form input[type=submit]'))
  .map(b => ({tag: b.tagName, type: b.type, id: b.id, name: b.name, text: b.innerText.trim(),
              cls: b.className, onclick: b.getAttribute('onclick'),
              visible: !!b.getClientRects().length}))"""
AFTER_JS = """() => ({
  url: location.href,
  dialogs: Array.from(document.querySelectorAll('.modal, [role=dialog], .swal2-container'))
    .filter(m => m.getClientRects().length).map(m => m.innerText.trim().slice(0, 400)),
  iframes: Array.from(document.querySelectorAll('iframe')).map(f => f.src),
  canvases: document.querySelectorAll('canvas').length,
  images: Array.from(document.querySelectorAll('.modal img, [role=dialog] img')).map(i => i.src),
  activeFields: Array.from(document.querySelectorAll('input')).filter(i => i.getClientRects().length)
    .map(i => ({name: i.name, type: i.type, placeholder: i.placeholder})),
  bodyTop: document.body.innerText.trim().slice(0, 700)})"""

with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page(viewport={"width": 960, "height": 900})
    page.goto(URL, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(1500)
    print("form  :", json.dumps(page.evaluate(
        "() => { const f = document.querySelector('form'); return f ? {action: f.action,"
        " method: f.method, id: f.id, onsubmit: f.getAttribute('onsubmit')} : null }")))
    print("buttons:", json.dumps(page.evaluate(BUTTONS_JS), indent=1))
    verify = page.get_by_text("VERIFY", exact=False)
    if verify.count():
        verify.first.click()
        page.wait_for_timeout(4000)
        page.screenshot(path=os.path.join(out, "after-verify.png"))
        print("\nafter clicking VERIFY (empty fields):")
        print(json.dumps(page.evaluate(AFTER_JS), indent=1))
    else:
        print("\nno VERIFY control found")
    browser.close()
print("\nsaved:", out)
