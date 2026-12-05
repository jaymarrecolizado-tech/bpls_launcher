# Portal Launcher

A local login launcher for BPLO, Treasury and Level 2 support portals (and any
other site you save). Everything stays on this machine. Built and verified on
Windows; macOS support is intended but untested.

## Run it

**Packaged build (recommended):** double-click `dist\PortalLauncher\PortalLauncher.exe`
(one-folder build, ~580 MB — most of it is the embedded Chromium),
or pin it to the taskbar. Rebuild it after code changes with:

```bash
.venv\Scripts\python -m PyInstaller PortalLauncher.spec --noconfirm
```

**From source:**

```bash
cd portal-launcher
python -m venv .venv                    # once
.venv/Scripts/python -m pip install -r requirements.txt   # Windows (once)
# macOS: python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt

.venv/Scripts/python main.py            # Windows   (macOS: .venv/bin/python main.py)
```

Both builds read the same vault and browser profiles, so records created in
one are there in the other.

## What it does

- **Master password vault** - logins are stored in one encrypted file
  (AES-256-GCM, key derived with Argon2id; the file header including the KDF
  parameters is authenticated). Wrong password or tampered file both refuse
  to open. The vault lives in the app data folder as
  `portal-launcher-vault.plv`, with the previous good copy kept beside it as
  `portal-launcher-vault.plv.bak` — if the main file is ever damaged, the app
  recovers from the backup automatically. Use **Change master password…** in
  the toolbar to rotate it (new password: at least 8 characters; the same
  minimum applies when creating a vault).
- **One-click login** - double-click a login (or select it and press Connect).
  A browser window opens with its own private profile, the app fills your
  username and password, and presses the sign-in button on plain forms.
  CAPTCHA, OTP and two-factor steps are left to you.
- **Remembered sessions** - each login keeps its own cookies in a private
  profile, so later Connect clicks usually land inside the portal with nothing
  to type. Two portals can be signed in at the same time without interfering.
- **Import / export** - CSV and Excel (.xlsx) import with automatic column
  matching (Name, Category, Link, Username, Password, Notes - other common
  header names work too). `CSV template…` writes a template with one example
  row per login shape: BPLO and Treasury rows carry link + username + password;
  a Level 2 Support row needs only its link. Import warns if BPLO/Treasury
  rows are missing credentials (they still open - sign-in just isn't automatic).
  Export includes passwords as plain text and warns before writing.
- **Launch session** - tick **one municipality row**, press **Launch session**
  (or right-click the row → Launch session), and its BPLO + Treasury + Level 2
  windows are arranged for you (logins without a link are skipped). Window
  geometry and other settings (idle-lock timeout, auto-submit) persist between
  runs — see **Settings…** in the toolbar. The arranged windows have a Back /
  Forward / Reload / Home bar and an address bar, and downloads go to your
  Downloads folder:

  | Ticked | One screen | With an extended screen |
  |---|---|---|
  | 1 login | maximized on the main screen | maximized on the main screen |
  | 2 logins | split left / right halves | first maximized on the main screen, second maximized on the extended screen |
  | 3 logins | BPLO left, Treasury right, Level 2 across the bottom | BPLO fills the main screen; extended screen shows Treasury left, Level 2 right |

  Slots follow category (BPLO → left/main, Treasury → right, Level 2 → bottom
  /extended-right) no matter what order you ticked. Double-clicking a single
  login (Connect) also opens it maximized.
- **Auto-lock** - after 10 minutes without input (configurable in
  **Settings…**) the app locks, closes the portal windows, and asks for the
  master password again. `Ctrl+L` locks immediately.
- **Clipboard hygiene** - copying a password clears the clipboard after 30
  seconds (only if you have not copied something else since).

## Keyboard / mouse

- Double-click a row: Connect
- Right-click a row: Connect, copy username/password, edit, delete
- `Ctrl+Return`: Connect · `Ctrl+L`: Lock now

## Data locations

| What | Windows | macOS |
|---|---|---|
| Vault file | `%APPDATA%\jayre-local\Portal Launcher\portal-launcher-vault.plv` | `~/Library/Application Support/jayre-local/Portal Launcher/` |
| Browser profiles | same folder, `profiles/<login-id>/` | same |

Copy the vault file between machines to move your logins (the browser profiles
do not need to move).

## Tests

```bash
.venv/Scripts/python tests/test_core.py        # encryption, backup, password change, import/export (no GUI)
.venv/Scripts/python tests/test_layout.py      # window arrangement plans (no GUI)
.venv/Scripts/python tests/test_first_run.py   # first-run vault creation (GUI dialog)
.venv/Scripts/python tests/gui_e2e.py          # real browser window; a window will flash
```

## Notes and limits

- If the master password is lost, the saved logins cannot be recovered.
- The injected fill script is a best effort for standard login forms. Pages
  with unusual markup (canvas logins, heavy CAPTCHAs) will need you to finish
  signing in manually; the session is remembered afterwards regardless.
- Packaged builds use PyInstaller (`PortalLauncher.spec`, one-folder layout —
  single-file builds of QtWebEngine apps are unreliable). The Windows build is
  verified; the macOS build from the same spec is untested.
