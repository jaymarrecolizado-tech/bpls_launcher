"""One isolated, persistent browser window per saved login.

Each window gets its own QWebEngineProfile with a private cookie store, so two
portals can stay signed in at the same time without sharing sessions. Data is
persisted per login, which is what makes the second click land inside the
portal with nothing to type.
"""
from __future__ import annotations

import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

from PySide6.QtCore import QMargins, QRect, QTimer, QUrl, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QSizePolicy,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .autofill import (
    FIND_LOGIN_JS,
    STRONG_LOGIN_LINK_SCORE,
    build_autofill_script,
    parse_result,
)
from .models import LoginRecord
from .paths import data_dir, profiles_root

MAX_AUTOFILL_PASSES = 6        # looks at each page before giving up on it
LATE_RENDER_RETRY_MS = 1500    # single-page apps may render the form late
LOGIN_CATEGORIES = {"admin", "bplo", "treasury"}  # these always expect a sign-in


def _log(record: LoginRecord, message: str) -> None:
    """Append a diagnostic line (never credential values) to autofill.log."""
    try:
        path = os.path.join(data_dir(), "autofill.log")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        stamp = datetime.now().strftime("%H:%M:%S")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{stamp} [{record.name}] {message}\n")
    except OSError:
        pass


def _persistent_cookies():
    """Cookies that outlive the session (the 'remember my login' kind)."""
    enum = getattr(QWebEngineProfile, "PersistentCookiesPolicy", None)
    if enum is not None:
        return enum.AllowPersistentCookies
    return getattr(QWebEngineProfile, "AllowPersistentCookies", None)


def _persistent_cache():
    enum = getattr(QWebEngineProfile, "HttpCacheType", None)
    if enum is not None:
        return enum.DiskHttpCache
    return getattr(QWebEngineProfile, "DiskHttpCache", None)


def frame_margins(window: QMainWindow) -> QMargins:
    """Thickness of the window's title bar and borders, as far as Qt knows it."""
    handle = window.windowHandle()
    if handle is not None:
        margins = handle.frameMargins()
        if not margins.isNull():
            return margins
    return QMargins()


def place_in_slot(window: QMainWindow, slot: QRect, retried: bool = False) -> None:
    """Show `window` at normal size with its WHOLE frame inside `slot`.

    On Windows, setGeometry() puts the page exactly where asked and lets the
    title bar hang above it. For a window sized to the screen that pushes the
    title bar - minimize / maximize / close buttons included - off the top of
    the display, so the page area is shrunk by the frame instead.
    """
    window.showNormal()
    margins = frame_margins(window)
    window.setGeometry(slot.adjusted(margins.left(), margins.top(),
                                     -margins.right(), -margins.bottom()))
    if margins.isNull() and not retried:
        # Qt had not measured the frame yet: give it a moment, try once more.
        def retry() -> None:
            try:
                place_in_slot(window, slot, retried=True)
            except RuntimeError:  # the window was closed in the meantime
                pass

        QTimer.singleShot(50, retry)


class LoginView(QWebEngineView):
    """A web view whose popups and target=_blank links stay inside the same profile."""

    def __init__(self, profile: QWebEngineProfile, parent=None):
        super().__init__(parent)
        self._profile = profile
        self._popup: QWebEngineView | None = None
        self.tab_opener = None  # callable(QUrl) -> opens a new tab (set by BrowserWindow)

    def createWindow(self, wintype):  # noqa: N802 (Qt naming)
        popup = QWebEngineView(self)
        popup.setPage(QWebEnginePage(self._profile, popup))
        popup.urlChanged.connect(self._absorb_popup)
        self._popup = popup
        return popup

    def _absorb_popup(self, url: QUrl) -> None:
        if self._popup is not None:
            if self.tab_opener is not None:
                self.tab_opener(url)
            else:
                self.load(url)
            self._popup.deleteLater()
            self._popup = None


class BrowserWindow(QMainWindow):
    """The window a Connect click opens for one saved login."""

    def __init__(self, record: LoginRecord, provider: Callable[[str], LoginRecord | None],
                 auto_submit: bool = True):
        super().__init__()
        self.record = record
        self._provider = provider
        self._auto_submit = auto_submit
        self._closed = False

        # Autofill is "armed" only for the pages the app itself opens: the
        # saved link plus at most one hop to the portal's sign-in page. It
        # never types into a page the user navigated to, and submits at most
        # once - so a wrong saved password cannot turn into repeated failed
        # sign-ins (and an account lockout).
        self._armed = bool(record.link) and (
            record.has_credentials
            or record.category.strip().lower() in LOGIN_CATEGORIES)
        self._passes = 0          # looks at the current page so far
        self._begun_seq = -1      # page sequence the current looks belong to
        self._submitted = False
        self._hops_left = 1
        self._seq = 0             # invalidates callbacks from a previous page
        self._allowed_host = (urlparse(record.link).hostname or "").lower()

        self.setWindowTitle(record.name or record.link)
        self.resize(1200, 800)
        # Explicit title-bar buttons: minimize / maximize / restore + close.
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowCloseButtonHint)

        root = profiles_root()
        storage = os.path.join(root, record.id)
        os.makedirs(storage, exist_ok=True)

        self.profile = QWebEngineProfile(record.id[:48])
        self.profile.setPersistentCookiesPolicy(_persistent_cookies())
        self.profile.setHttpCacheType(_persistent_cache())
        self.profile.setPersistentStoragePath(storage)
        downloads = Path.home() / "Downloads"
        self._download_dir = downloads if downloads.is_dir() else Path.home()
        self.profile.setDownloadPath(str(self._download_dir))
        self.profile.downloadRequested.connect(self._on_download_requested)

        page = QWebEnginePage(self.profile, self)
        self.view = LoginView(self.profile, self)
        self.view.setPage(page)

        # Tabs: the first tab is the autofill tab; extra tabs share the profile.
        self.tabs = QTabWidget(self)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.addTab(self.view, (record.name or "Tab")[:28])
        new_tab_btn = QToolButton(self.tabs)
        new_tab_btn.setText("+")
        new_tab_btn.setToolTip("New tab (Ctrl+T)")
        new_tab_btn.clicked.connect(lambda: self._new_tab())
        self.tabs.setCornerWidget(new_tab_btn, Qt.Corner.TopRightCorner)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        # Thin accent progress line across the top while pages load.
        self.progress = QProgressBar()
        self.progress.setObjectName("browserProgress")
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        self.progress.hide()
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.progress)
        column.addWidget(self.tabs)
        self.setCentralWidget(holder)

        # Minimal navigation: portals log out, redirect, and offer downloads.
        nav = self.addToolBar("navigation")
        nav.setMovable(False)
        for label, slot in (("Back", self._cur_back), ("Forward", self._cur_forward),
                            ("Reload", self._cur_reload), ("Home", self._cur_home),
                            ("Autofill", self._manual_autofill),
                            ("Find", self._toggle_find)):
            act = QAction(label, self)
            act.triggered.connect(slot)
            nav.addAction(act)
        self.address = QLineEdit(record.link)
        self.address.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.address.returnPressed.connect(self._navigate_from_bar)
        nav.addWidget(self.address)
        self._wire_view(self.view)

        # Find bar (Ctrl+F), docked at the bottom like browser find UI.
        find_bar = QToolBar("find", self)
        self.addToolBar(Qt.ToolBarArea.BottomToolBarArea, find_bar)
        find_bar.setMovable(False)
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find in page")
        self.find_edit.textChanged.connect(lambda _t: self._do_find(False))
        find_bar.addWidget(self.find_edit)
        for label, slot in (("Previous", lambda: self._do_find(True)),
                            ("Next", lambda: self._do_find(False))):
            act = QAction(label, self)
            act.triggered.connect(slot)
            find_bar.addAction(act)
        self._case_btn = QToolButton(self)
        self._case_btn.setText("Aa")
        self._case_btn.setCheckable(True)
        self._case_btn.setToolTip("Match case")
        self._case_btn.clicked.connect(lambda: self._do_find(False))
        find_bar.addWidget(self._case_btn)
        self._find_status = QLabel()
        find_bar.addWidget(self._find_status)
        done_act = QAction("Done", self)
        done_act.triggered.connect(self._toggle_find)
        find_bar.addAction(done_act)
        find_bar.hide()
        self._find_bar = find_bar

        QShortcut(QKeySequence("Ctrl+F"), self, self._toggle_find)
        QShortcut(QKeySequence("Ctrl+T"), self, lambda: self._new_tab())

        page.loadStarted.connect(self._on_load_started)
        page.loadFinished.connect(self._on_load_finished)
        page.loadProgress.connect(self._on_progress)

        # The ibpls portal uses /{municipality}{province}/login. Saved sheets
        # sometimes carry a bare /{municipality} link (404) - rebuild it from
        # the record's municipality + province so Gattaran -> gattarancagayan.
        initial_link = record.link
        parsed_link = urlparse(record.link)
        host = (parsed_link.hostname or "").lower()
        if record.category.strip().lower() in LOGIN_CATEGORIES and host.endswith("ibpls.com"):
            slug = re.sub(
                r"[^a-z0-9]", "",
                unicodedata.normalize("NFKD",
                                      (record.municipality + record.province))
                .encode("ascii", "ignore").decode().lower())
            if slug:
                expected = f"/{slug}/login"
                if parsed_link.path.rstrip("/") != expected:
                    initial_link = f"{parsed_link.scheme or 'https'}://{host}{expected}"
                    _log(record, f"corrected portal link: {record.link!r} -> {initial_link!r}")
        self.view.load(QUrl(initial_link))
        _log(record, f"open link={initial_link!r} (saved {record.link!r}) category={record.category!r} "
                     f"has_user={bool(record.username)} has_pass={bool(record.password)} "
                     f"armed={self._armed} auto_submit={auto_submit}")
        if not self._armed and record.category.strip().lower() in LOGIN_CATEGORIES:
            self.statusBar().showMessage(
                "Autofill is off for this login: no saved username/password yet. "
                "Add them via Edit in Portal Launcher, then press Autofill here.", 0)

    # -- tabs ------------------------------------------------------------
    def _current_view(self) -> LoginView | None:
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, LoginView) else None

    def _wire_view(self, view: LoginView) -> None:
        view.tab_opener = lambda url: self._new_tab(url)
        view.urlChanged.connect(lambda url, v=view: self._on_view_url(v, url))
        view.titleChanged.connect(
            lambda title, v=view: self._set_tab_text(v, title))

    def _set_tab_text(self, view: LoginView, text: str) -> None:
        index = self.tabs.indexOf(view)
        if index >= 0 and text.strip():
            self.tabs.setTabText(index, text.strip()[:28])

    def _on_view_url(self, view: LoginView, url: QUrl) -> None:
        if url.isEmpty():
            return
        host = url.host()
        if host:
            self._set_tab_text(view, host)
        if view is self._current_view() and not self.address.hasFocus():
            self.address.setText(url.toString())

    def _on_tab_changed(self, _index: int) -> None:
        view = self._current_view()
        if view is not None and not self.address.hasFocus():
            self.address.setText(view.url().toString())

    def _new_tab(self, url: QUrl | None = None) -> LoginView:
        view = LoginView(self.profile, self)
        view.setPage(QWebEnginePage(self.profile, view))
        self._wire_view(view)
        index = self.tabs.addTab(view, "New Tab")
        self.tabs.setCurrentIndex(index)
        if url is not None and not url.isEmpty():
            view.load(url)
        else:
            self.address.clear()
            self.address.setFocus()
        return view

    def _close_tab(self, index: int) -> None:
        view = self.tabs.widget(index)
        if view is None:
            return
        if self.tabs.count() == 1:
            self.close()  # closing the last tab closes the window
            return
        if view is self.view:  # the autofill tab: retire autofill with it
            self._armed = False
            self._submitted = True
            self.view = None
        self.tabs.removeTab(index)
        view.deleteLater()

    # -- navigation / downloads ----------------------------------------
    def _cur_back(self) -> None:
        if (v := self._current_view()) is not None:
            v.back()

    def _cur_forward(self) -> None:
        if (v := self._current_view()) is not None:
            v.forward()

    def _cur_reload(self) -> None:
        if (v := self._current_view()) is not None:
            v.reload()

    def _cur_home(self) -> None:
        if (v := self._current_view()) is not None:
            v.load(QUrl(self.record.link))

    def _navigate_from_bar(self) -> None:
        view = self._current_view()
        text = self.address.text().strip()
        if view is None or not text:
            return
        if "://" not in text and ("." in text or text.startswith("localhost")):
            text = "https://" + text
        view.load(QUrl(text))

    # -- find in page -----------------------------------------------------
    def _toggle_find(self) -> None:
        if self._find_bar.isVisible():
            self._find_bar.hide()
            if (v := self._current_view()) is not None:
                v.setFocus()
            return
        self._find_bar.show()
        self.find_edit.setFocus()
        self.find_edit.selectAll()
        if self.find_edit.text():
            self._do_find(False)

    def _do_find(self, backward: bool) -> None:
        view = self._current_view()
        text = self.find_edit.text()
        if view is None or not text:
            self._find_status.setText("")
            return
        flags = 0
        if backward:
            flags |= 1  # QWebEnginePage.FindBackward
        if self._case_btn.isChecked():
            flags |= 2  # QWebEnginePage.FindCaseSensitive
        view.findText(text, QWebEnginePage.FindFlag(flags),
                      lambda found: self._find_status.setText(
                          "" if found else "Not found"))

    def _on_download_requested(self, download) -> None:
        try:
            download.setDownloadDirectory(str(self._download_dir))
            download.resume()
        except RuntimeError:
            return  # download item already gone
        self.statusBar().showMessage(
            f"Downloading to {self._download_dir} …", 8000)

    # -- autofill -------------------------------------------------------
    def _current_record(self) -> LoginRecord:
        return self._provider(self.record.id) or self.record

    def _on_load_started(self) -> None:
        # A new page invalidates whatever was still pending for the old one.
        self._seq += 1
        # Re-arm per page (redirects/intermediate pages must not permanently
        # disarm autofill): the JS host check still restricts typing to the
        # saved site, and _submitted latches so we never submit twice.
        if not self._submitted and self._current_record().has_credentials:
            self._armed = True

    def _on_load_finished(self, ok: bool) -> None:
        self.progress.setValue(100)
        self.progress.hide()
        if not ok and not self._closed:
            self.statusBar().showMessage(
                "This page failed to load. Check the address above, then press Reload.",
                10000)
        self._begin_page_look()

    def _on_progress(self, value: int) -> None:
        if value == 100:
            # A page with a request that never completes can hold loadFinished
            # back long after it is usable - look at it now rather than wait.
            self._begin_page_look()
        elif value > 0:
            self.progress.setValue(value)
            self.progress.show()

    def _disarm(self, message: str) -> None:
        """Stop autofilling in this window; say why in the status bar (stays until next event)."""
        self._armed = False
        _log(self.record, f"disarm: {message or '(silent)'}")
        if message and not self._closed:
            self.statusBar().showMessage(message, 0)

    def _manual_autofill(self) -> None:
        """User pressed Autofill: re-arm and look at the current page again."""
        if self._closed:
            return
        if self.view is None:
            self.statusBar().showMessage(
                "The autofill tab was closed. Reopen this login to use autofill.", 0)
            return
        self._armed = True
        self._submitted = False
        self._passes = 0
        self._hops_left = 1
        _log(self.record, "manual Autofill pressed")
        self.statusBar().showMessage("Autofill: looking for a sign-in form on this page…", 0)
        self._look_at_page()

    def _begin_page_look(self) -> None:
        """Start looking at the page that just loaded (once per page)."""
        if self._closed or self.view is None or not self._armed or self._begun_seq == self._seq:
            return
        self._begun_seq = self._seq
        self._passes = 0
        self._look_at_page()

    def _look_at_page(self) -> None:
        """One look at the current page: fill the form, or find the sign-in link."""
        if self._closed or self.view is None or not self._armed or self._submitted:
            return
        if self._passes >= MAX_AUTOFILL_PASSES:
            self._disarm("Could not find a sign-in form on this page. If the portal has "
                         "moved it, open it once in this window and sign in; the session "
                         "is remembered afterwards.")
            return
        self._passes += 1
        record = self._current_record()
        seq = self._seq
        script = build_autofill_script(record.username, record.password,
                                       host=self._allowed_host,
                                       auto_submit=self._auto_submit)
        self.view.page().runJavaScript(
            script, 0, lambda raw, seq=seq: self._on_fill_result(raw, seq))

    def _on_fill_result(self, raw, seq: int) -> None:
        if self._closed or self.view is None or not self._armed or seq != self._seq:
            return
        result = parse_result(raw)
        if not result:
            return  # the page went away mid-run; whatever replaced it reports on its own
        _log(self.record, f"fill result pass={self._passes} {result}")
        if result.get("skipped"):
            if result.get("reason") == "different site":
                self._disarm("Could not reach the portal (check your connection or DNS) "
                             "or the page moved to another site - nothing was typed.")
            else:
                self._disarm("")  # sign-up / reset / change-password screen: leave it
            return
        if result.get("submitted"):
            self._submitted = True
            self._disarm("Entered your username and password and pressed sign-in.")
            return
        if result.get("filledUser") or result.get("filledPass"):
            self._disarm("Entered your username and password - check them, then press "
                         "sign-in.")
            return
        if result.get("alreadyFilled"):
            self._disarm("The sign-in fields are already filled - press sign-in.")
            return
        if int(result.get("passFields") or 0) > 0:
            if not self._current_record().has_credentials:
                self._disarm("No saved username or password for this login. Sign in by "
                             "hand, or edit the login to add them.")
            return
        # No sign-in form here: this may be a landing page whose LOGIN is a
        # link - including one folded away inside a hamburger menu when the
        # window is narrow. A clear match is followed at once; a weak one only
        # after the form has had time to render.
        minimum = STRONG_LOGIN_LINK_SCORE if self._passes == 1 else 1
        self.view.page().runJavaScript(
            FIND_LOGIN_JS, 0,
            lambda raw, seq=seq: self._on_login_link(raw, seq, minimum))

    def _on_login_link(self, raw, seq: int, minimum: int) -> None:
        if (self._closed or self.view is None or not self._armed
                or self._submitted or seq != self._seq):
            return
        result = parse_result(raw)
        if not result:
            return
        _log(self.record, f"login-link search pass={self._passes} minimum={minimum} {result}")
        url = ""
        if result.get("found") and int(result.get("score") or 0) >= minimum:
            url = result.get("url") or ""
        if url and url != self.view.url().toString() and self._hops_left > 0:
            self._hops_left -= 1
            if not self._closed:
                self.statusBar().showMessage(
                    "No sign-in form on this page - opening the portal's sign-in "
                    "page…", 6000)
            self.view.load(QUrl(url))
            return
        if self._passes < MAX_AUTOFILL_PASSES:
            QTimer.singleShot(LATE_RENDER_RETRY_MS, self._look_at_page)
        else:
            self._disarm("")

    def closeEvent(self, event):  # noqa: N802 (Qt naming)
        self._closed = True
        self._armed = False
        # Tear the views (which own their pages) down before the profile, in
        # that order, to avoid WebEngine teardown warnings.
        super().closeEvent(event)
        for i in range(self.tabs.count()):
            widget = self.tabs.widget(i)
            if widget is not None:
                widget.deleteLater()
        if self.view is not None:
            self.view.deleteLater()
        self.profile.deleteLater()
