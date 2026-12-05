"""The scripts injected into portal pages: find the sign-in page, then fill it.

Two pieces, both shared with the Playwright probe so they cannot drift:
- FIND_LOGIN_JS   finds the portal's own sign-in link on a landing page
- AUTOFILL_TEMPLATE types the credentials into a plain sign-in form

Safety rules baked into the scripts:
- credentials are only ever typed into the site of the saved link
- registration / password-reset / change-password screens are left alone
- a form with several password boxes (new + confirm) is never filled
"""
from __future__ import annotations

import json

# Single source of truth for matching (used by the app and the Playwright probe).
USER_HINTS_JS = r"/user|email|login|logon|account|identity|employee/i"
SUBMIT_HINTS_JS = r"/log\s?in|sign\s?in|submit|enter|continue/i"

# A sign-in link scoring at least this is followed at once (its path ends in
# /login *and* its text says Login / Sign in). Weaker matches wait one retry.
STRONG_LOGIN_LINK_SCORE = 5

AUTOFILL_TEMPLATE = r"""
(function () {
  var CREDS = @@CREDS@@;
  var USER_HINTS = @@USER_HINTS@@;
  var SUBMIT_HINTS = @@SUBMIT_HINTS@@;
  var AUTOSUBMIT = @@AUTOSUBMIT@@;
  var ALLOWED = @@ALLOWED@@;
  var out = {passFields: 0, userFields: 0, filledUser: false, filledPass: false,
             submitted: false, alreadyFilled: false, skipped: false, reason: ''};

  function visible(el) {
    if (!el || !el.getClientRects().length) return false;
    var s = window.getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none' &&
           el.disabled !== true && el.readOnly !== true;
  }

  // Only ever type credentials into the site the saved link belongs to.
  var host = location.hostname.toLowerCase();
  if (ALLOWED && host !== ALLOWED && host.slice(-(ALLOWED.length + 1)) !== '.' + ALLOWED) {
    out.skipped = true; out.reason = 'different site'; return out;
  }
  // Never touch sign-up, password-reset or change-password screens.
  var page = (location.pathname + ' ' + document.title).toLowerCase();
  if (/regist|sign\s?up|forgot|reset|change.?password|new.?password/.test(page)) {
    out.skipped = true; out.reason = 'not a sign-in page'; return out;
  }

  function isUsername(el) {
    if (!(el instanceof HTMLInputElement)) return false;
    if (['text', 'email', 'tel', ''].indexOf(el.type) === -1) return false;
    if (el.autocomplete === 'username') return true;
    var blob = [el.name, el.id, el.placeholder, el.autocomplete,
                el.getAttribute('aria-label')].join(' ');
    return USER_HINTS.test(blob);
  }

  function setValue(el, value) {
    var proto = el instanceof HTMLTextAreaElement
      ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    var setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
    setter.call(el, value);
    el.dispatchEvent(new Event('input', {bubbles: true}));
    el.dispatchEvent(new Event('change', {bubbles: true}));
  }

  var passes = Array.prototype.filter.call(
    document.querySelectorAll('input[type=password]'), visible);
  out.passFields = passes.length;
  if (!passes.length) { out.reason = 'no visible password field'; return out; }

  // A sign-in form has exactly one password box. Several (new + confirm) means
  // a change-password or sign-up form, which must not be filled.
  var form = passes[0].form;
  if (form) {
    var inForm = Array.prototype.filter.call(
      form.querySelectorAll('input[type=password]'), visible);
    if (inForm.length > 1) {
      out.skipped = true; out.reason = 'several password fields'; return out;
    }
  }

  var users = Array.prototype.filter.call(
    document.querySelectorAll('input'), isUsername).filter(visible);
  if (!users.length) {
    // Fallback: the first visible text input in the password's form.
    var scope = form || document;
    users = Array.prototype.filter.call(scope.querySelectorAll('input'), function (el) {
      return visible(el) && el instanceof HTMLInputElement &&
             ['text', 'email', ''].indexOf(el.type) !== -1;
    }).slice(0, 1);
  }
  out.userFields = users.length;

  // Fill only what is empty; a portal that pre-fills the username still gets
  // its password typed.
  var userHas = users.length > 0 && users[0].value !== '';
  var passHas = passes[0].value !== '';
  if (userHas && passHas) { out.alreadyFilled = true; return out; }

  if (!userHas && users.length) {
    setValue(users[0], CREDS.username || '');
    out.filledUser = users[0].value !== '';
  }
  if (!passHas) {
    setValue(passes[0], CREDS.password || '');
    out.filledPass = passes[0].value !== '';
  }
  if (!out.filledUser && !out.filledPass) { out.reason = 'nothing to type'; return out; }

  // Press the button only for a complete sign-in form (username + password),
  // never for a lone password box on some other screen.
  var complete = users.length > 0 && users[0].value !== '' && passes[0].value !== '';
  if (AUTOSUBMIT && complete && form) {
    var submit = form.querySelector('button[type=submit], input[type=submit]');
    if (!submit || !visible(submit)) {
      var buttons = Array.prototype.filter.call(form.querySelectorAll('button'), visible);
      var hinted = buttons.filter(function (b) {
        return SUBMIT_HINTS.test((b.textContent || '') + ' ' + (b.className || ''));
      });
      submit = hinted.length === 1 ? hinted[0] : null;
    }
    if (submit && visible(submit)) {
      submit.click();
      out.submitted = true;
    } else if (typeof form.requestSubmit === 'function') {
      form.requestSubmit();
      out.submitted = true;
    }
  }
  return out;
})()
"""

def _as_json_text(script: str) -> str:
    """Make a script report as JSON text instead of a JavaScript object.

    This PySide6 build hands objects and arrays back from runJavaScript as an
    empty string (numbers, strings and booleans arrive intact), so an object
    result is silently lost. JSON text always survives; parse_result() reads
    it back on the Python side.
    """
    return "JSON.stringify(" + script + ")"


# Finds the portal's own sign-in link on a landing page that has no form.
# Hidden links count too: at narrow window widths the portal folds its LOGIN
# link away inside the hamburger menu. Same-site links only, never clicked -
# the caller decides whether to navigate.
FIND_LOGIN_JS = _as_json_text(r"""
(function () {
  var TEXT_EXACT = /^\s*(log\s?in|sign\s?in)\s*$/i;
  var TEXT_LOOSE = /log\s?in|sign\s?in/i;
  var here = location.host;
  function score(a) {
    var raw = a.getAttribute('href') || '';
    if (!raw || raw.charAt(0) === '#') return 0;
    // Same protocol and same site as the page itself: no javascript: or
    // mailto: pseudo-links, and never a hop to some other site.
    if (a.protocol !== location.protocol) return 0;
    try { if (new URL(a.href).host !== here) return 0; } catch (e) { return 0; }
    var s = 0;
    var target = a.pathname + a.search;
    if (/\/login\/?([?#].*)?$/i.test(target)) s += 4;   // .../login
    else if (/login/i.test(a.pathname)) s += 1;         // "login" in the path
    var text = (a.textContent || '').trim();
    if (TEXT_EXACT.test(text)) s += 3;
    else if (TEXT_LOOSE.test(text)) s += 1;
    if (a.getClientRects().length) s += 1;              // visible beats hidden
    return s;
  }
  var best = null, bestScore = 0, links = document.links;
  for (var i = 0; i < links.length; i++) {
    var s = score(links[i]);
    if (s > bestScore) { best = links[i]; bestScore = s; }
  }
  return best ? {found: true, url: best.href, score: bestScore,
                 text: (best.textContent || '').trim().slice(0, 30)} : {found: false};
})()
""")


def parse_result(value) -> dict:
    """What runJavaScript handed back, as a dict ({} when there is nothing).

    Accepts the JSON text our scripts return, and a plain dict too for builds
    where objects do come through. Never raises: a page that navigates away
    mid-script reports nothing, and that must not take the caller down.
    """
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value[:1] == "{":
        try:
            parsed = json.loads(value)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def build_autofill_script(username: str, password: str, host: str | None = None,
                          auto_submit: bool = True) -> str:
    creds = json.dumps({"username": username or "", "password": password or ""})
    # Escape "@" so credential text can never contain the @@…@@ sentinels.
    creds = creds.replace("@", "\\u0040")
    script = (AUTOFILL_TEMPLATE
            .replace("@@CREDS@@", creds)
            .replace("@@USER_HINTS@@", USER_HINTS_JS)
            .replace("@@SUBMIT_HINTS@@", SUBMIT_HINTS_JS)
            .replace("@@AUTOSUBMIT@@", "true" if auto_submit else "false")
            .replace("@@ALLOWED@@", json.dumps((host or "").lower() or None)))
    return _as_json_text(script)
