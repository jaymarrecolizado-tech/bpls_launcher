"""Render the real UI with demo data and save screenshots for design review.

Runs the actual widgets (no fakes): main window with three demo logins, the
empty state, the add/edit dialog and the unlock dialog. A few windows may
flash briefly on screen.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
app = QApplication(sys.argv)

from app.theme import app_icon, apply_theme

app.setWindowIcon(app_icon())
apply_theme(app)

from PySide6.QtTest import QTest

from app.models import LoginRecord
from app.paths import vault_path
from app.store import Vault

here = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp(prefix="pl-ui-")
os.environ["PORTAL_LAUNCHER_DATA_DIR"] = tmp

vault = Vault.create(vault_path(), "demo-pw")
portal = "https://bpbc.ibpls.com/piatcagayan/login"


def muni_records(muni: str, prov: str, level2_link: str = "") -> list[LoginRecord]:
    """Simulates one wide-format import row expanded into its four logins."""
    records = [
        LoginRecord(name=f"{muni} - Admin", category="Admin", link=portal,
                    username=f"adm-{muni.lower()}", password="pw",
                    municipality=muni, province=prov),
        LoginRecord(name=f"{muni} - BPLO", category="BPLO", link=portal,
                    username=f"bplo-{muni.lower()}", password="pw",
                    municipality=muni, province=prov),
        LoginRecord(name=f"{muni} - Treasury", category="Treasury", link=portal,
                    username=f"tre-{muni.lower()}", password="pw",
                    municipality=muni, province=prov),
        LoginRecord(name=f"{muni} - Level 2", category="Level 2 Support",
                    link=level2_link, municipality=muni, province=prov),
    ]
    return records


vault.records = (
    muni_records("Piat", "Cagayan", "https://support.example.gov.ph/console")
    + muni_records("Santa Ana", "Cagayan")  # no Level 2 link yet: button shows disabled
)
vault.save()

from app.main_window import MainWindow, RecordDialog, UnlockDialog

win = MainWindow(app, vault_path(), vault)
win.resize(880, 540)
win.show()
QTest.qWait(500)
win.grab().save(os.path.join(here, "ui-main.png"))

# Empty state: a second window with no records at all.
empty_vault = Vault.create(os.path.join(tmp, "empty.plv"), "demo-pw")
win2 = MainWindow(app, os.path.join(tmp, "empty.plv"), empty_vault)
win2.resize(880, 540)
win2.show()
QTest.qWait(400)
win2.grab().save(os.path.join(here, "ui-empty.png"))
win2.close()

dialog = RecordDialog(parent=None, record=vault.records[0],
                      categories=vault.categories())
dialog.show()
QTest.qWait(300)
dialog.grab().save(os.path.join(here, "ui-record.png"))
dialog.close()

unlock = UnlockDialog()
unlock.show()
QTest.qWait(300)
unlock.grab().save(os.path.join(here, "ui-unlock.png"))
unlock.close()

win.close()
QTest.qWait(200)
print("PREVIEW SHOTS SAVED")
