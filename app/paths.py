"""Where the app keeps its data: the vault file and per-login browser profiles."""
from __future__ import annotations

import os


def data_dir() -> str:
    """Base data folder. Overridable with PORTAL_LAUNCHER_DATA_DIR (used by tests)."""
    env = os.environ.get("PORTAL_LAUNCHER_DATA_DIR")
    if env:
        return env
    from PySide6.QtCore import QStandardPaths

    return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)


def vault_path() -> str:
    return os.path.join(data_dir(), "portal-launcher-vault.plv")


def profiles_root() -> str:
    return os.path.join(data_dir(), "profiles")
