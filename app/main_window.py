"""Main window: unlock flow, login list, import/export, idle lock."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEvent, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QBrush, QClipboard, QColor, QFont, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QMenu,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .browser_window import BrowserWindow, place_in_slot
from .importer import (
    _normalize_link,
    export_csv,
    export_xlsx,
    import_file,
    write_wide_template,
)
from .layout import plan_layout, slot_key
from .models import LoginRecord
from .paths import profiles_root, vault_path
from .store import Vault, VaultError, WrongPassword
from .theme import ACCENT, ACCENT_DIM, TEXT_MUTED, icon as theme_icon

IDLE_LOCK_SECONDS = 600  # 10 minutes
CLIPBOARD_WIPE_MS = 30_000
DEFAULT_CATEGORIES = ["BPLO", "Treasury", "Level 2 Support", "Admin"]
LOGIN_BUTTON_HEIGHT = 32
LOGIN_BUTTON_MIN_WIDTH = 104


def location_parts(record: LoginRecord) -> tuple[str, str]:
    """Municipality and province; parsed from the name for old records."""
    if record.municipality or record.province:
        return record.municipality, record.province
    municipality, province = "", ""
    suffix = f" - {record.category}"
    if record.category and record.name.endswith(suffix):
        municipality = record.name[: -len(suffix)]
    if municipality and record.notes.startswith(municipality + ", "):
        province = record.notes[len(municipality) + 2:]
    return municipality, province


class SetupDialog(QDialog):
    """First run: create the master password."""

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.vault: Vault | None = None
        self.setWindowTitle("Welcome to Portal Launcher")
        self.setMinimumWidth(480)

        self.pw1 = QLineEdit()
        self.pw1.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw2 = QLineEdit()
        self.pw2.setEchoMode(QLineEdit.EchoMode.Password)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 24)
        layout.setSpacing(10)

        glyph = QLabel()
        glyph.setPixmap(theme_icon("lock", ACCENT).pixmap(40, 40))
        glyph.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        heading = QLabel("Welcome to Portal Launcher")
        heading.setObjectName("heading")
        heading.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        sub = QLabel(
            "Your logins live in one encrypted file on this computer.\n"
            "Choose a master password to protect it. If it is lost,\n"
            "the saved logins cannot be recovered.")
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        sub.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        path_label = QLabel(path)
        path_label.setObjectName("tinyhint")
        path_label.setWordWrap(True)
        path_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        layout.addWidget(glyph)
        layout.addWidget(heading)
        layout.addWidget(sub)
        layout.addSpacing(6)

        form = QFormLayout()
        form.addRow("Master password:", self.pw1)
        form.addRow("Repeat it:", self.pw2)
        layout.addLayout(form)
        layout.addSpacing(4)
        layout.addWidget(path_label)

        buttons = QHBoxLayout()
        create = QPushButton("Create vault")
        create.setProperty("variant", "primary")
        create.setDefault(True)
        cancel = QPushButton("Quit")
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(create)
        layout.addLayout(buttons)
        create.clicked.connect(self._create)
        cancel.clicked.connect(self.reject)

    def _create(self) -> None:
        pw = self.pw1.text()
        if len(pw) < 8:
            QMessageBox.warning(
                self, "Portal Launcher",
                "Choose a master password of at least 8 characters.")
            return
        if pw != self.pw2.text():
            QMessageBox.warning(self, "Portal Launcher", "The two passwords do not match.")
            return
        try:
            self.vault = Vault.create(vault_path(), pw)
        except (VaultError, OSError) as exc:
            QMessageBox.critical(
                self, "Portal Launcher", f"Could not create the vault:\n{exc}")
            return
        self.accept()


class UnlockDialog(QDialog):
    """Ask for the master password; the caller verifies it by opening the vault."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.password = ""
        self.setWindowTitle("Portal Launcher - locked")
        self.setMinimumWidth(400)

        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 26, 28, 22)
        layout.setSpacing(10)

        glyph = QLabel()
        glyph.setPixmap(theme_icon("lock", ACCENT).pixmap(40, 40))
        glyph.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        heading = QLabel("Portal Launcher")
        heading.setObjectName("heading")
        heading.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        sub = QLabel("Enter your master password to unlock.")
        sub.setObjectName("muted")
        sub.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        layout.addWidget(glyph)
        layout.addWidget(heading)
        layout.addWidget(sub)
        layout.addSpacing(6)

        form = QFormLayout()
        form.addRow("Master password:", self.pw)
        layout.addLayout(form)

        buttons = QHBoxLayout()
        unlock = QPushButton("Unlock")
        unlock.setProperty("variant", "primary")
        unlock.setDefault(True)
        quit_btn = QPushButton("Quit")
        buttons.addStretch(1)
        buttons.addWidget(quit_btn)
        buttons.addWidget(unlock)
        layout.addLayout(buttons)
        unlock.clicked.connect(self._unlock)
        quit_btn.clicked.connect(self.reject)
        self.pw.returnPressed.connect(self._unlock)

    def _unlock(self) -> None:
        self.password = self.pw.text()
        if not self.password:
            QMessageBox.warning(self, "Portal Launcher", "Enter the master password.")
            return
        self.accept()


class ChangePasswordDialog(QDialog):
    """Change the master password (re-encrypts the vault with a fresh key)."""

    def __init__(self, vault: Vault, parent=None):
        super().__init__(parent)
        self.vault = vault
        self.setWindowTitle("Change master password")
        self.setMinimumWidth(420)
        self.current = QLineEdit()
        self.new = QLineEdit()
        self.repeat = QLineEdit()
        for field in (self.current, self.new, self.repeat):
            field.setEchoMode(QLineEdit.EchoMode.Password)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.addRow("Current password:", self.current)
        form.addRow("New password:", self.new)
        form.addRow("Repeat it:", self.repeat)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        cancel = QPushButton("Cancel")
        change = QPushButton("Change password")
        change.setProperty("variant", "primary")
        change.setDefault(True)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(change)
        layout.addLayout(buttons)
        change.clicked.connect(self._change)
        cancel.clicked.connect(self.reject)

    def _change(self) -> None:
        new = self.new.text()
        if len(new) < 8:
            QMessageBox.warning(self, "Portal Launcher",
                                "The new password needs at least 8 characters.")
            return
        if new != self.repeat.text():
            QMessageBox.warning(self, "Portal Launcher", "The two passwords do not match.")
            return
        try:
            self.vault.change_password(self.current.text(), new)
        except WrongPassword:
            QMessageBox.warning(self, "Portal Launcher",
                                "That is not the current master password.")
            return
        except (VaultError, OSError) as exc:
            QMessageBox.critical(self, "Portal Launcher", f"Could not save:\n{exc}")
            return
        self.accept()


class SettingsDialog(QDialog):
    """Idle-lock timeout, autofill behavior, and appearance."""

    def __init__(self, idle_seconds: int, auto_submit: bool, parent=None,
                 theme_mode: str = "dark"):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(380)
        segmented = QWidget()
        segmented.setObjectName("segmentedBar")
        seg_row = QHBoxLayout(segmented)
        seg_row.setContentsMargins(2, 2, 2, 2)
        seg_row.setSpacing(2)
        self._theme_group = QButtonGroup(self)
        self._theme_group.setExclusive(True)
        for label, mode in (("Dark", "dark"), ("Light", "light")):
            btn = QToolButton()
            btn.setText(label)
            btn.setCheckable(True)
            btn.setProperty("segmented", True)
            btn.setProperty("mode", mode)
            btn.setChecked(mode == theme_mode)
            self._theme_group.addButton(btn)
            seg_row.addWidget(btn)
        self.theme_bar = segmented
        self.idle_spin = QSpinBox()
        self.idle_spin.setRange(1, 120)
        self.idle_spin.setSuffix(" minutes")
        self.idle_spin.setValue(max(1, round(idle_seconds / 60)))
        self.autosubmit_check = QCheckBox("Press sign-in automatically after filling")
        self.autosubmit_check.setChecked(auto_submit)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.addRow("Theme:", self.theme_bar)
        form.addRow("Lock after idle:", self.idle_spin)
        layout.addLayout(form)
        layout.addWidget(self.autosubmit_check)
        buttons = QHBoxLayout()
        cancel = QPushButton("Cancel")
        save = QPushButton("Save")
        save.setProperty("variant", "primary")
        save.setDefault(True)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)
        save.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)

    @property
    def idle_seconds(self) -> int:
        return self.idle_spin.value() * 60

    @property
    def theme_mode(self) -> str:
        for btn in self._theme_group.buttons():
            if btn.isChecked():
                return str(btn.property("mode") or "dark")
        return "dark"


class MunicipalityCredentialsDialog(QDialog):
    """Show and change the saved credentials of every login in a municipality."""

    def __init__(self, municipality: str, records: list[LoginRecord],
                 on_save: Callable[[], None], parent=None):
        super().__init__(parent)
        self._records = list(records)
        self._on_save = on_save
        self.setWindowTitle(f"Credentials — {municipality or 'Municipality'}")
        self.setMinimumWidth(560)

        layout = QVBoxLayout(self)
        heading = QLabel(f"{municipality or 'Municipality'} — saved credentials")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        hint = QLabel("These are the values imported into the vault. Edit them here "
                      "and press Save to update the encrypted vault.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._user_fields: dict[str, QLineEdit] = {}
        self._pass_fields: dict[str, QLineEdit] = {}
        for record in self._records:
            title = QLabel(f"{record.category or 'Login'}  ·  {record.name}")
            title.setStyleSheet(
                f"color: {theme.current_palette()['ACCENT_DIM']}; font-weight: 600;")
            layout.addWidget(title)

            form = QFormLayout()
            user = QLineEdit(record.username)
            user.setPlaceholderText("no username saved")
            password = QLineEdit(record.password)
            password.setEchoMode(QLineEdit.EchoMode.Password)
            password.setPlaceholderText("no password saved")
            show = QToolButton()
            show.setText("Show")
            show.setProperty("variant", "ghost")
            show.clicked.connect(
                lambda *_, p=password: p.setEchoMode(
                    QLineEdit.EchoMode.Normal
                    if p.echoMode() == QLineEdit.EchoMode.Password
                    else QLineEdit.EchoMode.Password))
            pw_row = QHBoxLayout()
            pw_row.addWidget(password)
            pw_row.addWidget(show)
            form.addRow("Username:", user)
            form.addRow("Password:", pw_row)
            if record.link:
                link = QLabel(record.link)
                link.setObjectName("tinyhint")
                form.addRow("Link:", link)
            layout.addLayout(form)
            self._user_fields[record.id] = user
            self._pass_fields[record.id] = password

        buttons = QHBoxLayout()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save credentials")
        save.setProperty("variant", "primary")
        save.setDefault(True)
        save.clicked.connect(self._save)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def _save(self) -> None:
        changed = 0
        for record in self._records:
            user = self._user_fields[record.id].text().strip()
            password = self._pass_fields[record.id].text()
            if user != record.username or password != record.password:
                record.username = user
                record.password = password
                record.touch()
                changed += 1
        if changed:
            self._on_save()
        self.accept()


class RecordDialog(QDialog):
    """Add or edit one login record."""

    def __init__(self, parent=None, record: LoginRecord | None = None,
                 categories: list[str] | None = None):
        super().__init__(parent)
        self.record = record
        self.setWindowTitle("Edit login" if record else "Add login")
        self.setMinimumWidth(440)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 22, 24, 20)
        outer.setSpacing(10)
        heading = QLabel("Edit login" if record else "Add login")
        heading.setObjectName("heading")
        outer.addWidget(heading)

        self.name_edit = QLineEdit()
        self.muni_edit = QLineEdit()
        self.prov_edit = QLineEdit()
        self.category_combo = QComboBox()
        self.category_combo.setEditable(True)
        seen: list[str] = []
        for cat in (categories or []) + DEFAULT_CATEGORIES:
            if cat and cat not in seen:
                seen.append(cat)
        self.category_combo.addItems(seen)
        self.link_edit = QLineEdit()
        self.user_edit = QLineEdit()
        self.pass_edit = QLineEdit()
        self.pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.show_pw = QPushButton("Show")
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setFixedHeight(64)

        if record:
            self.name_edit.setText(record.name)
            muni, prov = location_parts(record)
            self.muni_edit.setText(muni)
            self.prov_edit.setText(prov)
            self.category_combo.setCurrentText(record.category)
            self.link_edit.setText(record.link)
            self.user_edit.setText(record.username)
            self.pass_edit.setText(record.password)
            self.notes_edit.setPlainText(record.notes)
        self.show_pw.clicked.connect(
            lambda: self.pass_edit.setEchoMode(
                QLineEdit.EchoMode.Normal
                if self.pass_edit.echoMode() == QLineEdit.EchoMode.Password
                else QLineEdit.EchoMode.Password))

        layout = QFormLayout()
        layout.addRow("Name *:", self.name_edit)
        layout.addRow("Municipality:", self.muni_edit)
        layout.addRow("Province:", self.prov_edit)
        layout.addRow("Category:", self.category_combo)
        layout.addRow("Link *:", self.link_edit)
        link_hint = QLabel("We add https:// for you if it is missing.")
        link_hint.setObjectName("tinyhint")
        layout.addRow(link_hint)
        layout.addRow("Username:", self.user_edit)
        pw_row = QHBoxLayout()
        pw_row.addWidget(self.pass_edit)
        pw_row.addWidget(self.show_pw)
        layout.addRow("Password:", pw_row)
        layout.addRow("Notes:", self.notes_edit)
        outer.addLayout(layout)
        buttons = QHBoxLayout()
        save = QPushButton("Save")
        save.setProperty("variant", "primary")
        save.setDefault(True)
        cancel = QPushButton("Cancel")
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        outer.addLayout(buttons)
        save.clicked.connect(self._save)
        cancel.clicked.connect(self.reject)
        self.show_pw.setProperty("variant", "ghost")

    def _save(self) -> None:
        name = self.name_edit.text().strip()
        link = _normalize_link(self.link_edit.text())
        if not name or not link:
            QMessageBox.warning(self, "Portal Launcher", "Name and Link are required.")
            return
        values = {
            "name": name,
            "link": link,
            "municipality": self.muni_edit.text().strip(),
            "province": self.prov_edit.text().strip(),
            "category": self.category_combo.currentText().strip(),
            "username": self.user_edit.text().strip(),
            "password": self.pass_edit.text(),
            "notes": self.notes_edit.toPlainText().strip(),
        }
        if self.record:
            for key, value in values.items():
                setattr(self.record, key, value)
            self.record.touch()
        else:
            self.record = LoginRecord(**values)
        self.accept()


class MainWindow(QMainWindow):
    def __init__(self, app: QApplication, path: str, vault: Vault):
        super().__init__()
        self.app = app
        self.path = path
        self.vault = vault
        self.windows: dict[str, BrowserWindow] = {}
        self._ticked: set[str] = set()
        self._last_activity = time.monotonic()
        self._clipboard_stash: str | None = None
        self._groups_cache: list[dict] | None = None

        settings = QSettings(self)
        self._idle_seconds = int(settings.value("idle_seconds", IDLE_LOCK_SECONDS))
        self._auto_submit = settings.value("auto_submit", True, type=bool)
        self._theme_mode = str(settings.value("theme", "dark") or "dark").lower()
        if self._theme_mode not in ("dark", "light"):
            self._theme_mode = "dark"
        self._toolbar_icons: list[tuple[QAction, str]] = []

        # Debounce search typing instead of rebuilding the table per keystroke.
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._refresh)

        self.setWindowTitle("Portal Launcher")
        self.resize(1320, 560)  # wide enough for the full toolbar at first run
        self._build_ui()
        geometry = settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)

        # Idle lock: watch for user activity anywhere in the app.
        self.app.installEventFilter(self)
        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(30_000)
        self._idle_timer.timeout.connect(self._check_idle)
        self._idle_timer.start()

        self._refresh_categories()
        self._refresh()

    # -- UI construction -------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header: title + live counts on the left, search and filter on the right.
        header_row = QHBoxLayout()
        header_row.setContentsMargins(16, 14, 16, 12)
        header_row.setSpacing(10)
        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        title = QLabel("Portal Launcher")
        title.setObjectName("heading")
        self.count_label = QLabel("")
        self.count_label.setObjectName("muted")
        title_box.addWidget(title)
        title_box.addWidget(self.count_label)
        header_row.addLayout(title_box)
        header_row.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search municipality, province or login…")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(320)
        self._search_action = self.search.addAction(
            theme_icon("search", theme.current_palette()["TEXT_MUTED"]),
            QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(lambda _text: self._search_timer.start())
        self.cat_filter = QComboBox()
        self.cat_filter.addItem("All categories")
        self.cat_filter.setMinimumWidth(170)
        self.cat_filter.currentTextChanged.connect(self._refresh)
        header_row.addWidget(self.search, 0)
        header_row.addWidget(self.cat_filter, 0)
        root.addLayout(header_row)

        # Page 1: the login table.
        table_page = QWidget()
        table_layout = QVBoxLayout(table_page)
        table_layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Municipality", "Province", "Logins"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.viewport().setMouseTracking(True)  # enables row hover highlight
        self.table.setWordWrap(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 240)
        self.table.setColumnWidth(1, 130)
        for col in range(3):
            header_item = self.table.horizontalHeaderItem(col)
            header_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft
                                         | Qt.AlignmentFlag.AlignVCenter)
        self.table.doubleClicked.connect(lambda _idx: self._launch_selected())
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        table_layout.addWidget(self.table)

        # Page 2: the empty state.
        empty_page = QWidget()
        empty_col = QVBoxLayout(empty_page)
        empty_col.setSpacing(8)
        e_icon = QLabel()
        e_icon.setPixmap(theme_icon("key", ACCENT).pixmap(46, 46))
        e_icon.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        e_head = QLabel("No logins yet")
        e_head.setObjectName("heading")
        e_head.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        e_sub = QLabel(
            "Add your first portal login, or import a spreadsheet you\n"
            "already keep (CSV or Excel). Everything stays on this computer.")
        e_sub.setObjectName("muted")
        e_sub.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        empty_buttons = QHBoxLayout()
        empty_buttons.setSpacing(8)
        e_import = QPushButton("Import a file…")
        e_import.clicked.connect(self._import)
        e_add = QPushButton("Add first login")
        e_add.setProperty("variant", "primary")
        e_add.setDefault(True)
        e_add.clicked.connect(self._add_record)
        empty_buttons.addStretch(1)
        empty_buttons.addWidget(e_import)
        empty_buttons.addWidget(e_add)
        empty_buttons.addStretch(1)
        empty_col.addStretch(2)
        empty_col.addWidget(e_icon)
        empty_col.addWidget(e_head)
        empty_col.addWidget(e_sub)
        empty_col.addSpacing(12)
        empty_col.addLayout(empty_buttons)
        empty_col.addStretch(3)

        self.stack = QStackedWidget()
        self.stack.addWidget(table_page)
        self.stack.addWidget(empty_page)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        # Toolbar with the runtime-drawn icon set.
        toolbar = self.addToolBar("main")
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(17, 17))
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        add_act = QAction("Add", self)
        add_act.setIcon(theme_icon("add"))
        add_act.triggered.connect(self._add_record)
        launch_act = self.launch_act = QAction("Launch session", self)
        launch_act.setIcon(theme_icon("grid"))
        launch_act.setShortcut(QKeySequence("Ctrl+Return"))
        launch_act.setToolTip(
            "Tick one municipality row, then launch BPLO + Treasury + Level 2 "
            "arranged across your screen(s)")
        launch_act.triggered.connect(self._launch_selected)
        import_act = QAction("Import…", self)
        import_act.setIcon(theme_icon("import"))
        import_act.triggered.connect(self._import)
        export_act = QAction("Export…", self)
        export_act.setIcon(theme_icon("export"))
        export_act.triggered.connect(self._export)
        template_act = QAction("CSV template", self)
        template_act.setIcon(theme_icon("template"))
        template_act.setToolTip(
            "Saves the municipality template to your Downloads folder - "
            "fill it in, then press Import…")
        template_act.triggered.connect(self._save_template)
        lock_act = QAction("Lock now", self)
        lock_act.setIcon(theme_icon("lock"))
        lock_act.setShortcut(QKeySequence("Ctrl+L"))
        lock_act.triggered.connect(self._lock)
        password_act = QAction("Change master password…", self)
        password_act.setIcon(theme_icon("key"))
        password_act.triggered.connect(self._change_master_password)
        settings_act = QAction("Settings…", self)
        settings_act.triggered.connect(self._open_settings)
        close_act = QAction("Close all", self)
        close_act.setIcon(theme_icon("close"))
        close_act.setToolTip("Close every open portal window")
        close_act.triggered.connect(self._close_all_windows)
        toolbar.addAction(add_act)
        toolbar.addAction(launch_act)
        toolbar.addSeparator()
        for act in (import_act, export_act, template_act):
            toolbar.addAction(act)
        toolbar.addSeparator()
        toolbar.addAction(password_act)
        toolbar.addAction(settings_act)
        toolbar.addAction(close_act)
        toolbar.addAction(lock_act)
        self._toolbar_icons = [
            (add_act, "add"), (launch_act, "grid"), (import_act, "import"),
            (export_act, "export"), (template_act, "template"),
            (password_act, "key"), (close_act, "close"), (lock_act, "lock"),
        ]
        self._recolor_icons()

        self.statusBar().showMessage(
            "Buttons open single logins · double-click a row or tick one and "
            "press Launch session for the arranged trio · Ctrl+L locks.", 12_000)

    # -- list ------------------------------------------------------------
    def _records_sorted(self) -> list[LoginRecord]:
        """Group by province, then municipality, then login type."""
        return sorted(
            self.vault.records,
            key=lambda r: (r.province.lower(), r.municipality.lower(),
                           slot_key(r.category, 99)[0], r.name.lower()))

    _location_parts = staticmethod(location_parts)

    def _municipality_groups(self) -> list[dict]:
        """One group per municipality (cached until the next _refresh).

        Records saved without a municipality (legacy imports) still join the
        group their name implies: "Piat - Level 2" lands in the Piat row.
        """
        if self._groups_cache is None:
            self._groups_cache = self._compute_municipality_groups()
        return self._groups_cache

    def _compute_municipality_groups(self) -> list[dict]:
        groups: dict[tuple, dict] = {}
        order: list[tuple] = []

        def new_group(key, municipality, province) -> dict:
            group = {"key": key, "municipality": municipality,
                     "province": province, "records": []}
            groups[key] = group
            order.append(key)
            return group

        # Pass 1: records with an explicit municipality form the groups.
        for record in self._records_sorted():
            municipality, province = self._location_parts(record)
            if not municipality:
                continue
            key = (province.lower(), municipality.lower())
            group = groups.get(key)
            if group is None:
                group = new_group(key, municipality, province)
            group["records"].append(record)

        # Pass 2: legacy records without a municipality attach to the group
        # their name implies, instead of becoming standalone rows.
        for record in self._records_sorted():
            if self._location_parts(record)[0]:
                continue
            implied = (record.name.split(" - ")[0].strip()
                       if " - " in record.name else "")
            target = None
            if implied:
                target = next(
                    (g for g in groups.values()
                     if g["municipality"].lower() == implied.lower()), None)
            if target is not None:
                target["records"].append(record)
                continue
            key = ("", record.name.lower())
            group = groups.get(key)
            if group is None:
                group = new_group(key, record.name,
                                  self._location_parts(record)[1])
            group["records"].append(record)

        return [groups[key] for key in order]

    def _refresh(self) -> None:
        text = self.search.text().strip().lower()
        cat = self.cat_filter.currentText()

        self._groups_cache = None  # records may have changed; recompute once here
        all_groups = self._municipality_groups()
        visible = []
        for group in all_groups:
            if cat != "All categories" and not any(
                    r.category == cat for r in group["records"]):
                continue
            haystack = " ".join(
                [group["municipality"], group["province"]]
                + [f"{r.name} {r.category} {r.link} {r.username}"
                   for r in group["records"]]).lower()
            if text and text not in haystack:
                continue
            visible.append(group)

        has_any = bool(self.vault.records)
        self.stack.setCurrentIndex(0 if has_any else 1)
        self.count_label.setText(self._count_text(all_groups))

        self.table.blockSignals(True)  # restoring tick states must not re-fire handlers
        self.table.setRowCount(len(visible))
        for row, group in enumerate(visible):
            muni_item = QTableWidgetItem(group["municipality"])
            muni_item.setData(Qt.ItemDataRole.UserRole, group["key"])
            muni_item.setFlags(muni_item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            muni_item.setCheckState(
                Qt.CheckState.Checked if group["key"] in self._ticked
                else Qt.CheckState.Unchecked)
            muni_item.setToolTip("Tick to include in Launch session")
            muni_font = muni_item.font()
            muni_font.setWeight(QFont.Weight.DemiBold)
            muni_item.setFont(muni_font)
            prov_item = QTableWidgetItem(group["province"] or "—")
            prov_item.setForeground(
                QBrush(QColor(theme.current_palette()["TEXT_MUTED"])))
            self.table.setItem(row, 0, muni_item)
            self.table.setItem(row, 1, prov_item)
            stale = self.table.cellWidget(row, 2)  # hide the previous pill row now
            if stale is not None:
                stale.setParent(None)
                stale.deleteLater()
            self.table.setCellWidget(
                row, 2, self._logins_widget(group["records"], group["municipality"]))
        self.table.blockSignals(False)
        if has_any and not visible:
            self.statusBar().showMessage("No municipalities match the search.", 5000)

    def _logins_widget(self, records: list[LoginRecord], municipality: str = "") -> QWidget:
        """The row's login buttons: Admin / BPLO / Treasury + Level 2 open."""
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(8, 2, 4, 2)
        layout.setSpacing(6)
        by_category: dict[str, LoginRecord] = {}
        for record in records:
            by_category.setdefault(record.category, record)

        buttons: list[tuple] = []
        for label, category in (("Admin", "Admin"), ("BPLO", "BPLO"),
                                ("Treasury", "Treasury")):
            record = by_category.get(category)
            if record is not None:
                tooltip = f"Open {record.name}"
                if not record.has_credentials:
                    tooltip += " (no saved credentials - you type them)"
                buttons.append((label, record, tooltip, True))
        for record in records:  # custom categories
            if record.category not in ("Admin", "BPLO", "Treasury",
                                       "Level 2 Support"):
                buttons.append((record.category or "Connect", record,
                                f"Open {record.name}", True))
        level2 = by_category.get("Level 2 Support")
        if level2 is not None:
            if level2.link:
                buttons.append(("Level 2", level2, f"Open {level2.link}", True))
            else:
                # Visible but disabled, so a missing link is never silent.
                buttons.append(("Level 2", level2,
                                "No link set - edit this login to add one", False))

        pills: list[QToolButton] = []

        def add_pill(label: str, tooltip: str, enabled: bool, on_click) -> QToolButton:
            pill = QToolButton()
            pill.setObjectName("loginBtn")
            pill.setText(label)
            pill.setToolTip(tooltip)
            pill.setEnabled(enabled)
            pill.ensurePolished()  # let the stylesheet settle before measuring
            if on_click is not None:
                pill.clicked.connect(on_click)
            layout.addWidget(pill)
            pills.append(pill)
            return pill

        for label, record, tooltip, enabled in buttons:
            add_pill(label, tooltip, enabled,
                     (lambda *_, record_id=record.id: self._connect_by_id(record_id))
                     if enabled else None)

        close_btn = None
        if any(r.id in self.windows for r in records):
            close_btn = add_pill(
                "✕",
                f"Close all open windows for {municipality}" if municipality
                else "Close all open windows for this municipality",
                True,
                lambda *_, recs=tuple(records), muni=municipality:
                self._close_windows_for(recs, muni))

        summary = "\n".join(
            f"{r.category or 'Login'}: {r.username or '(no username)'} — "
            f"{'password saved' if r.password else 'no password'}"
            for r in records)
        add_pill("Edit",
                 f"Saved credentials for {municipality or 'this municipality'}:\n"
                 f"{summary}\n\nClick to view and edit them",
                 True,
                 lambda *_, recs=tuple(records), muni=municipality:
                 self._edit_municipality(recs, muni))

        # Measure instead of guessing pixels: the fixed 32 px box left barely
        # any room around the label, which is what made the pills look cramped.
        metrics = pills[0].fontMetrics()
        width = max(LOGIN_BUTTON_MIN_WIDTH,
                    max(metrics.horizontalAdvance(p.text()) for p in pills) + 40)
        height = max(LOGIN_BUTTON_HEIGHT,
                     metrics.height() + 22)
        for pill in pills:
            pill.setFixedHeight(height)
            pill.setMinimumWidth(width)
            if pill is not close_btn:  # the ✕ stays compact
                pill.setFixedWidth(width)
        if close_btn is not None:
            close_btn.setFixedWidth(max(40, close_btn.sizeHint().width()))
        self.table.verticalHeader().setDefaultSectionSize(height + 16)
        layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        layout.addStretch(1)
        return holder

    def _on_item_changed(self, item) -> None:
        group_key = item.data(Qt.ItemDataRole.UserRole)
        if group_key is None:
            return
        if item.checkState() == Qt.CheckState.Checked:
            self._ticked.add(group_key)
        else:
            self._ticked.discard(group_key)
        self._update_launch_label()

    def _update_launch_label(self) -> None:
        count = len(self._ticked)
        self.launch_act.setText(
            "Launch session" if count == 0 else f"Launch session ({count})")

    def _count_text(self, groups: list[dict] | None = None) -> str:
        municipalities = len(groups) if groups is not None else len(self._municipality_groups())
        logins = len(self.vault.records)
        return (f"{municipalities} municipalit{'y' if municipalities == 1 else 'ies'}"
                f" · {logins} login{'s' if logins != 1 else ''}")

    @staticmethod
    def _display_link(link: str) -> str:
        if not link:
            return "—"
        return QUrl(link).host() or link

    def _refresh_categories(self) -> None:
        current = self.cat_filter.currentText()
        self.cat_filter.blockSignals(True)
        self.cat_filter.clear()
        self.cat_filter.addItem("All categories")
        for cat in self.vault.categories():
            self.cat_filter.addItem(cat)
        idx = self.cat_filter.findText(current)
        self.cat_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self.cat_filter.blockSignals(False)

    def _group_at_row(self, row: int) -> dict | None:
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        key = item.data(Qt.ItemDataRole.UserRole)
        if key is None:
            return None
        return next((g for g in self._municipality_groups() if g["key"] == key), None)

    # -- record actions ----------------------------------------------------
    def _add_record(self) -> None:
        dialog = RecordDialog(self, categories=self.vault.categories())
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.record:
            candidate = dialog.record
            duplicate = next(
                (r for r in self.vault.records
                 if r.name.lower() == candidate.name.lower()
                 and r.category.lower() == candidate.category.lower()), None)
            if duplicate is not None:
                answer = QMessageBox.question(
                    self, "Portal Launcher",
                    f"A login named “{duplicate.name}” ({duplicate.category}) "
                    "already exists. Add another one anyway?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if answer != QMessageBox.StandardButton.Yes:
                    return
            self.vault.add(candidate)
            self._refresh_categories()
            self._refresh()

    def _edit_record(self, record: LoginRecord) -> None:
        dialog = RecordDialog(self, record=record, categories=self.vault.categories())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.vault.update()
            self._refresh_categories()
            self._refresh()

    def _delete_record(self, record: LoginRecord) -> None:
        answer = QMessageBox.question(
            self, "Portal Launcher",
            f"Delete “{record.name}”?\n\nIts saved browser session on this "
            "computer is deleted too; you will sign in again if you re-add it.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            window = self.windows.pop(record.id, None)
            if window is not None:
                window.close()
            self.vault.remove(record.id)
            shutil.rmtree(os.path.join(profiles_root(), record.id), ignore_errors=True)
            self._refresh_categories()
            self._refresh()

    # -- connect -----------------------------------------------------------
    def _spawn(self, record: LoginRecord) -> BrowserWindow:
        """Open a fresh window for this login, replacing any old one."""
        existing = self.windows.pop(record.id, None)
        if existing is not None:
            existing.close()
        window = BrowserWindow(record, self.vault.get, auto_submit=self._auto_submit)
        self.windows[record.id] = window

        def refresh_rows() -> None:
            try:
                self._refresh()
            except RuntimeError:  # main window already gone during shutdown
                pass

        def forget(*_, window=window):
            # Only forget while the mapping still points at THIS window,
            # otherwise a replaced window's cleanup would drop the new one.
            if self.windows.get(record.id) is window:
                self.windows.pop(record.id, None)
                QTimer.singleShot(0, refresh_rows)

        window.destroyed.connect(forget)
        window.show()
        QTimer.singleShot(0, refresh_rows)  # show this row's ✕ close button
        return window

    def _connect_by_id(self, record_id: str) -> None:
        record = self.vault.get(record_id)
        if record is None:
            self.statusBar().showMessage("That login is no longer in the vault.", 4000)
            return
        if not record.link:
            QMessageBox.information(
                self, "Portal Launcher", "This login has no link. Edit it and add one.")
            return
        window = self._spawn(record)
        window.showMaximized()  # single login: fill the screen

    def _edit_municipality(self, records, municipality: str = "") -> None:
        """Edit every saved credential for one municipality in one dialog."""
        dialog = MunicipalityCredentialsDialog(
            municipality, list(records), self.vault.save, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._refresh()

    def _close_windows_for(self, records, municipality: str = "") -> None:
        """Close every open portal window belonging to these records."""
        closed = 0
        for record in records:
            window = self.windows.pop(record.id, None)
            if window is not None:
                window.close()
                closed += 1
        label = municipality or "this municipality"
        self.statusBar().showMessage(
            f"Closed {closed} window(s) for {label}." if closed
            else f"No open windows for {label}.", 6000)
        self._refresh()

    def _close_all_windows(self) -> None:
        """Close every open portal window, whatever municipality it belongs to."""
        count = len(self.windows)
        for window in list(self.windows.values()):
            window.close()
        self.windows.clear()
        self.statusBar().showMessage(
            f"Closed {count} portal window(s)." if count else "No portal windows open.", 6000)
        self._refresh()

    def _launch_selected(self) -> None:
        ticked_keys = set(self._ticked)
        groups = [g for g in self._municipality_groups() if g["key"] in ticked_keys]
        if not groups:
            self.statusBar().showMessage(
                "Tick one municipality row, then press Launch session.", 6000)
            return
        if len(groups) > 1:
            self.statusBar().showMessage(
                "Launch one municipality at a time - untick the others.", 6000)
            return
        group = groups[0]
        by_category: dict[str, LoginRecord] = {}
        for record in group["records"]:
            by_category.setdefault(record.category, record)
        trio = [by_category.get(category)
                for category in ("BPLO", "Treasury", "Level 2 Support")]
        # A Level 2 entry without a link cannot open anything - skip it here.
        trio = [r for r in trio if r is not None and r.link]
        if not trio:
            self.statusBar().showMessage(
                "This municipality has no BPLO/Treasury/Level 2 logins to launch.",
                6000)
            return

        windows = [self._spawn(r) for r in trio]
        screens = QApplication.screens()
        primary = QApplication.primaryScreen()
        ordered = ([primary] if primary is not None else []) + [
            s for s in screens if s is not primary]
        if not ordered:
            ordered = [self.screen()]
        plan = plan_layout(trio, [s.availableGeometry() for s in ordered])
        for record, mode, screen_index, rect in plan:
            window = self.windows.get(record.id)
            if window is None:
                continue
            screen = ordered[min(screen_index, len(ordered) - 1)]
            window.setScreen(screen)
            if mode == "maximize" or rect is None:
                window.move(screen.availableGeometry().topLeft())
                window.showMaximized()
            else:
                # Normal size, with the title bar and its buttons on screen.
                place_in_slot(window, rect)
        self.statusBar().showMessage(
            f"Launched {len(windows)} browser window(s) for {group['municipality']}.",
            6000)

    # -- import / export -----------------------------------------------------
    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import credentials", "",
            "Credentials (*.csv *.xlsx *.xlsm);;All files (*)")
        if not path:
            return
        try:
            imported = import_file(path)
        except Exception as exc:  # user-facing: bad file, unreadable, no columns
            QMessageBox.critical(self, "Import failed", str(exc))
            return
        if not imported:
            QMessageBox.information(
                self, "Portal Launcher", "No rows with a Name or Link were found in that file.")
            return

        # Re-importing a municipality sheet UPDATES the matching logins
        # (matched by name + category) instead of stacking duplicates.
        added = updated = unchanged = 0
        fields = ("link", "username", "password", "notes", "municipality", "province")
        for candidate in imported:
            match = next(
                (r for r in self.vault.records
                 if r.name.lower() == candidate.name.lower()
                 and r.category.lower() == candidate.category.lower()),
                None)
            if match is None:
                self.vault.records.append(candidate)
                added += 1
                continue
            if all(getattr(match, f) == getattr(candidate, f) for f in fields):
                unchanged += 1
                continue
            for f in fields:
                setattr(match, f, getattr(candidate, f))
            match.touch()
            updated += 1
        if added or updated:
            self.vault.save()
        self._refresh_categories()
        self._refresh()
        QMessageBox.information(
            self, "Import complete",
            f"{added} new · {updated} updated · {unchanged} already up to date.")

        missing = [
            r.name for r in imported
            if any(k in r.category.lower() for k in ("bplo", "treasur"))
            and (not r.username or not r.password)
        ]
        if missing:
            QMessageBox.information(
                self, "Imported, but sign-in will not be automatic",
                "These BPLO/Treasury logins have no username or password, so "
                "you will have to type those at the portal:\n\n"
                + "\n".join(missing))

    def _export(self) -> None:
        if not self.vault.records:
            QMessageBox.information(self, "Portal Launcher", "Nothing to export yet.")
            return
        answer = QMessageBox.warning(
            self, "Export includes passwords",
            "The exported file contains your passwords as plain text. "
            "Anyone with the file can read them.\n\nContinue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export credentials", "portal-logins.xlsx",
            "Excel (*.xlsx);;CSV (*.csv)")
        if not path:
            return
        try:
            if path.lower().endswith(".csv"):
                export_csv(self.vault.records, path)
            else:
                export_xlsx(self.vault.records, path)
        except Exception as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        self.statusBar().showMessage(f"Exported to {path}", 8000)

    def _save_template(self) -> None:
        """Save the municipality template straight into Downloads (or Desktop)."""
        home = Path.home()
        folder = next(
            (f for f in (home / "Downloads", home / "Desktop", home) if f.is_dir()),
            Path.cwd())
        target = folder / "portal-municipality-template.csv"
        copy_number = 1
        while target.exists():  # never overwrite a template being filled in
            target = folder / f"portal-municipality-template-{copy_number}.csv"
            copy_number += 1
        try:
            write_wide_template(str(target))
        except Exception as exc:
            QMessageBox.critical(self, "Portal Launcher", f"Could not save the template:\n{exc}")
            return

        box = QMessageBox(self)
        box.setWindowTitle("Template saved")
        box.setText(
            "Template saved:\n" + str(target) +
            "\n\nOne row per municipality. Fill in the usernames and passwords, "
            "save the file, then press Import… and choose it.")
        open_folder = box.addButton("Open folder", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Close", QMessageBox.ButtonRole.AcceptRole)
        box.exec()
        if box.clickedButton() is open_folder:
            try:
                os.startfile(str(folder))  # Windows
            except AttributeError:
                import subprocess
                subprocess.Popen(["open", str(folder)])  # macOS

    # -- clipboard -----------------------------------------------------------
    def _copy_secret(self, text: str, label: str) -> None:
        if not text:
            self.statusBar().showMessage(f"No {label.lower()} saved for this login.", 4000)
            return
        clipboard = QApplication.clipboard()
        clipboard.setText(text, QClipboard.Mode.Clipboard)
        self._clipboard_stash = text
        self.statusBar().showMessage(
            f"{label} copied - the clipboard clears in 30 seconds.", 6000)

        def wipe() -> None:
            if self._clipboard_stash is not None and clipboard.text() == self._clipboard_stash:
                clipboard.clear()
                self._clipboard_stash = None

        QTimer.singleShot(CLIPBOARD_WIPE_MS, wipe)

    def _context_menu(self, pos) -> None:
        group = self._group_at_row(self.table.rowAt(pos.y()))
        if group is None:
            return
        menu = QMenu(self)
        close_group = menu.addAction(
            f"Close open windows for {group['municipality']}")
        close_group.setEnabled(any(r.id in self.windows for r in group["records"]))
        close_group.triggered.connect(
            lambda *_, recs=tuple(group["records"]), muni=group["municipality"]:
            self._close_windows_for(recs, muni))
        menu.addSeparator()
        launch = menu.addAction("Launch session (BPLO + Treasury + Level 2)")
        launch.setEnabled(any(r.category in ("BPLO", "Treasury", "Level 2 Support")
                              for r in group["records"]))

        def launch_group(*_, key=group["key"]):
            self._ticked = {key}
            self._update_launch_label()
            self._refresh()
            self._launch_selected()

        launch.triggered.connect(launch_group)
        menu.addSeparator()
        for record in group["records"]:
            sub = menu.addMenu(record.name)
            connect = sub.addAction("Connect / open")
            connect.setEnabled(bool(record.link))
            connect.triggered.connect(
                lambda *_, rid=record.id: self._connect_by_id(rid))
            sub.addAction("Copy username",
                          lambda *_, r=record: self._copy_secret(r.username, "Username"))
            sub.addAction("Copy password",
                          lambda *_, r=record: self._copy_secret(r.password, "Password"))
            sub.addSeparator()
            sub.addAction("Edit", lambda *_, r=record: self._edit_record(r))
            sub.addAction("Delete", lambda *_, r=record: self._delete_record(r))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    # -- locking -------------------------------------------------------------
    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt naming)
        event_type = event.type()
        activity = (
            event_type == QEvent.Type.KeyPress
            or event_type == QEvent.Type.MouseButtonPress
            or event_type == QEvent.Type.MouseButtonRelease
            or event_type == QEvent.Type.Wheel
            or event_type == QEvent.Type.MouseMove
        )
        if activity:
            self._last_activity = time.monotonic()
        return super().eventFilter(obj, event)

    def _check_idle(self) -> None:
        if time.monotonic() - self._last_activity >= self._idle_seconds:
            self._lock(auto=True)

    def _change_master_password(self) -> None:
        dialog = ChangePasswordDialog(self.vault, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.statusBar().showMessage(
                "Master password changed. Your logins were re-encrypted.", 8000)

    def _recolor_icons(self) -> None:
        pal = theme.current_palette()
        for action, name in self._toolbar_icons:
            action.setIcon(theme_icon(name, pal["ICON_COLOR"]))
        if hasattr(self, "_search_action"):
            self._search_action.setIcon(theme_icon("search", pal["TEXT_MUTED"]))

    def _set_theme(self, mode: str) -> None:
        self._theme_mode = "light" if str(mode).lower() == "light" else "dark"
        theme.apply_theme(self.app, self._theme_mode)
        QSettings(self).setValue("theme", self._theme_mode)
        self._recolor_icons()
        self._refresh()

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self._idle_seconds, self._auto_submit, self,
                                theme_mode=self._theme_mode)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._idle_seconds = dialog.idle_seconds
            self._auto_submit = dialog.autosubmit_check.isChecked()
            settings = QSettings(self)
            settings.setValue("idle_seconds", self._idle_seconds)
            settings.setValue("auto_submit", self._auto_submit)
            if dialog.theme_mode != self._theme_mode:
                self._set_theme(dialog.theme_mode)
            self.statusBar().showMessage(
                "Settings saved. Auto-submit applies to windows opened from now on.",
                8000)

    def _lock(self, auto: bool = False) -> None:
        self.vault.lock()
        for window in list(self.windows.values()):
            window.close()
        self.windows.clear()
        if auto:
            minutes = max(1, round(self._idle_seconds / 60))
            QMessageBox.information(
                self, "Portal Launcher",
                f"Locked after {minutes} minute(s) without activity.")
        while True:
            dialog = UnlockDialog(self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                self.close()
                return
            try:
                self.vault = Vault.open(self.path, dialog.password)
                break
            except WrongPassword:
                QMessageBox.warning(self, "Portal Launcher", "Wrong password.")
            except (VaultError, OSError) as exc:
                QMessageBox.critical(self, "Portal Launcher", str(exc))
                self.close()
                return
        self._refresh_categories()
        self._refresh()

    def closeEvent(self, event):  # noqa: N802 (Qt naming)
        QSettings(self).setValue("geometry", self.saveGeometry())
        self.app.removeEventFilter(self)
        for window in list(self.windows.values()):
            window.close()
        self.vault.lock()
        super().closeEvent(event)


def run_app(app: QApplication) -> int:
    path = vault_path()
    vault: Vault | None = None
    if not Vault.exists(path):
        setup = SetupDialog(path)
        if setup.exec() != QDialog.DialogCode.Accepted or setup.vault is None:
            return 0
        vault = setup.vault
    else:
        while vault is None:
            dialog = UnlockDialog()
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return 0
            try:
                vault = Vault.open(path, dialog.password)
            except WrongPassword:
                QMessageBox.warning(None, "Portal Launcher", "Wrong password.")
            except (VaultError, OSError) as exc:
                QMessageBox.critical(None, "Portal Launcher", str(exc))
                return 0

    window = MainWindow(app, path, vault)
    window.show()
    return app.exec()
