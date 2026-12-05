"""First-run regression test.

Reproduces the exact scenario that failed on 2026-12-05: a brand-new machine
where the app-data folder does not exist yet. Types a master password into the
real SetupDialog, clicks the real "Create vault" button, and asserts the vault
file is created and can be reopened.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Data dir with deliberately missing parents, like a real first run.
os.environ["PORTAL_LAUNCHER_DATA_DIR"] = os.path.join(
    tempfile.mkdtemp(prefix="pl-first-run-"), "jayre-local", "Portal Launcher")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QPushButton

QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
app = QApplication(sys.argv)

from PySide6.QtTest import QTest

from app.main_window import SetupDialog
from app.paths import vault_path
from app.store import Vault

dialog = SetupDialog(vault_path())
dialog.show()
QTest.keyClicks(dialog.pw1, "brand-new-machine-pw")
QTest.keyClicks(dialog.pw2, "brand-new-machine-pw")

create_button = next(
    b for b in dialog.findChildren(QPushButton) if b.text() == "Create vault")
QTest.mouseClick(create_button, Qt.MouseButton.LeftButton)
QTest.qWait(1500)  # allow for Argon2 key derivation

assert dialog.result() == QDialog.DialogCode.Accepted, (
    f"Create vault did not accept the dialog (result={dialog.result()}), "
    "the same symptom the user reported")
assert dialog.vault is not None, "dialog did not produce a vault"
assert Vault.exists(vault_path()), f"no vault file at {vault_path()}"

reopened = Vault.open(vault_path(), "brand-new-machine-pw")
assert reopened.records == []

print("FIRST RUN PASS: Create vault worked on a machine-like fresh state")
print("  vault at:", vault_path())
