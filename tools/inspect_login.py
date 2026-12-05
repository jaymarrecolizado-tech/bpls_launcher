"""Inspect a portal login page and report how the app's autofill would map it.

For every frame on the page (main frame and iframes), reports:
- every password input and username candidate with their attributes
- which fields the app's heuristics would pick (same rules, from app.autofill)
- the visible submit buttons
- a screenshot for eyeballing

Never types into fields and never submits forms - zero risk of lockouts.

Usage:
  python tools/inspect_login.py URL [--out DIR] [--headless]

Requires the playwright package (drives the installed Edge via channel="msedge").
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.autofill import SUBMIT_HINTS_JS, USER_HINTS_JS

# Mirrors the selection logic in app/autofill.py AUTOFILL_TEMPLATE, but only
# reports - it never sets values and never clicks.
PROBE_JS_TEMPLATE = r"""
(function () {
  var USER_HINTS = @@USER_HINTS@@;
  var SUBMIT_HINTS = @@SUBMIT_HINTS@@;
  function visible(el) {
    if (!el || !el.getClientRects().length) return false;
    var s = window.getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none' &&
           el.disabled !== true && el.readOnly !== true;
  }
  function describe(el) {
    return {
      type: el.type || '', name: el.name || '', id: el.id || '',
      placeholder: el.placeholder || '', autocomplete: el.autocomplete || '',
      aria: el.getAttribute('aria-label') || '',
      classes: String(el.className || '').slice(0, 90),
      visible: visible(el), readonly: el.readOnly === true,
      disabled: el.disabled === true,
      prefilled: String(el.value || '') !== ''
    };
  }
  var passes = Array.prototype.slice.call(document.querySelectorAll('input[type=password]'));
  var users = Array.prototype.filter.call(
    document.querySelectorAll('input'), function (el) {
      if (!(el instanceof HTMLInputElement)) return false;
      if (['text', 'email', 'tel', ''].indexOf(el.type) === -1) return false;
      if (el.autocomplete === 'username') return true;
      var blob = [el.name, el.id, el.placeholder, el.autocomplete,
                  el.getAttribute('aria-label')].join(' ');
      return USER_HINTS.test(blob);
    });
  var passVis = passes.filter(visible);
  var userVis = users.filter(visible);
  var form = passVis.length && passVis[0].form;
  var buttons = Array.prototype.filter.call(
    document.querySelectorAll('button[type=submit], input[type=submit], button'),
    visible).slice(0, 8).map(function (b) {
      return {
        text: String(b.textContent || b.value || '').trim().slice(0, 40),
        type: b.type || '',
        inLoginForm: form ? form.contains(b) : false,
        hinted: SUBMIT_HINTS.test(String(b.textContent || '') + ' ' + String(b.className || ''))
      };
    });
  return {
    frameUrl: location.href,
    isMainFrame: window.top === window,
    passwordInputs: passes.map(describe),
    usernameCandidates: users.slice(0, 6).map(describe),
    chosenUser: userVis.length ? describe(userVis[0]) : null,
    chosenPass: passVis.length ? describe(passVis[0]) : null,
    submitButtons: buttons
  };
})()
"""


def probe_js() -> str:
    return (PROBE_JS_TEMPLATE
            .replace("@@USER_HINTS@@", USER_HINTS_JS)
            .replace("@@SUBMIT_HINTS@@", SUBMIT_HINTS_JS))


def probe_page(page, settle_seconds: float = 4.0) -> dict:
    """Wait for the page to settle, then probe every frame."""
    page.wait_for_load_state("domcontentloaded", timeout=45_000)
    time.sleep(settle_seconds)  # SPA logins often render late
    frames = []
    for frame in page.frames:
        try:
            result = frame.evaluate(probe_js())
        except Exception as exc:  # cross-origin or gone frames
            result = {"frameUrl": frame.url, "error": str(exc)[:200]}
        frames.append(result)
    return {"pageUrl": page.url, "title": page.title(), "frames": frames}


def summarize(report: dict) -> str:
    lines = [f"Page: {report['title'] or '(no title)'}", f"URL:  {report['pageUrl']}", ""]
    verdict = "NO_PASSWORD_FIELD"
    for f in report["frames"]:
        if "error" in f:
            lines.append(f"  frame (unreadable): {f['frameUrl'][:90]}  [{f['error']}]")
            continue
        tag = "MAIN FRAME" if f.get("isMainFrame") else "IFRAME"
        pass_vis = [p for p in f.get("passwordInputs", []) if p.get("visible")]
        if pass_vis and f.get("chosenPass"):
            lines.append(f"  [{tag}] {f['frameUrl'][:90]}")
            lines.append(f"    password -> chosen: name={f['chosenPass']['name']!r} "
                         f"id={f['chosenPass']['id']!r} type={f['chosenPass']['type']!r} "
                         f"({len(pass_vis)} visible password field(s))")
            chosen = f.get("chosenUser")
            if chosen:
                lines.append(f"    username -> chosen: name={chosen['name']!r} "
                             f"id={chosen['id']!r} type={chosen['type']!r} "
                             f"autocomplete={chosen['autocomplete']!r}")
            else:
                lines.append("    username -> NOT MATCHED by the app's heuristics")
            submits = [b for b in f.get("submitButtons", []) if b["inLoginForm"] or b["hinted"]]
            if submits:
                b = submits[0]
                lines.append(f"    submit   -> {b['text']!r} (inLoginForm={b['inLoginForm']}, "
                             f"hinted={b['hinted']})")
            else:
                lines.append("    submit   -> no visible submit button in the login form")
            verdict = "MAPPED_IN_IFRAME" if not f.get("isMainFrame") else "MAPPED"
        elif f.get("passwordInputs"):
            lines.append(f"  [{tag}] has password input(s) but none visible: "
                         f"{f['frameUrl'][:90]}")
    lines.insert(3, f"Verdict: {verdict}"
                    + ("  <- app needs per-frame autofill support"
                       if verdict == "MAPPED_IN_IFRAME" else ""))
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "probes"))
    parser.add_argument("--headless", action="store_true",
                        help="run Edge headless (default: headed, better for bot-checked portals)")
    args = parser.parse_args()

    out_dir = Path(args.out)
    host = urlparse(args.url).hostname or "page"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = out_dir / f"{host}-{stamp}"
    run_dir.mkdir(parents=True, exist_ok=True)

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=args.headless)
        page = browser.new_page(viewport={"width": 1280, "height": 850})
        page.goto(args.url, timeout=60_000, wait_until="domcontentloaded")
        report = probe_page(page)
        page.screenshot(path=str(run_dir / "page.png"), full_page=False)
        browser.close()

    (run_dir / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = summarize(report)
    (run_dir / "summary.txt").write_text(summary, encoding="utf-8")
    print(summary)
    print(f"\nSaved: {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
