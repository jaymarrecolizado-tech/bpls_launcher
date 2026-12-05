"""Launch session through the real code path.

Ticks a municipality, runs the same handler the Launch session button calls,
and checks the windows that come up: the arrangement (BPLO left, Treasury
right, Level 2 below) and the thing that was once wrong with it - every
window's title bar, minimize / maximize / close buttons included, must be ON
SCREEN. Qt puts a window's page exactly where asked and lets the title bar
hang above it, so a window sized to the screen used to lose its buttons off
the top edge.

Browser windows cover the screen for a few seconds. No network needed.

Usage: python tests/gui_launch.py
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
app = QApplication(sys.argv)

from app.layout import plan_layout
from app.main_window import MainWindow
from app.models import LoginRecord
from app.paths import vault_path
from app.store import Vault
from app.theme import apply_theme

apply_theme(app)

here = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp(prefix="pl-launch-")
os.environ["PORTAL_LAUNCHER_DATA_DIR"] = tmp


def page_url(name: str) -> str:
    return "file:///" + os.path.join(here, name).replace("\\", "/")


def settle(ms: int) -> None:
    for _ in range(ms // 50):
        QTest.qWait(50)


vault = Vault.create(os.path.join(tmp, "vault.plv"), "test-master-pw")
login = page_url("login_page.html")


def municipality(name: str, level2_link: str) -> list[LoginRecord]:
    """One wide-format import row expanded into its four logins."""
    rows = []
    for category, user in (("Admin", "adm"), ("BPLO", "bplo"), ("Treasury", "tre")):
        rows.append(LoginRecord(name=f"{name} - {category}", category=category, link=login,
                                username=f"{user}-{name.lower()}", password="pw",
                                municipality=name, province="Cagayan"))
    rows.append(LoginRecord(name=f"{name} - Level 2", category="Level 2 Support",
                            link=level2_link, municipality=name, province="Cagayan"))
    return rows


vault.records = (municipality("Piat", page_url("landing_page.html"))
                 + municipality("Santa Ana", ""))  # no Level 2 link: two logins
vault.save()

win = MainWindow(app, vault_path(), vault)
win.show()
settle(500)

available = app.primaryScreen().availableGeometry()
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"   <- {detail}" if not ok else ""),
          flush=True)


def tick(municipality_name: str) -> None:
    for row in range(win.table.rowCount()):
        item = win.table.item(row, 0)
        if item is not None and item.text() == municipality_name:
            item.setCheckState(Qt.CheckState.Checked)  # what the user's click does
            return
    raise AssertionError(f"no row for {municipality_name}")


def untick_all() -> None:
    for row in range(win.table.rowCount()):
        win.table.item(row, 0).setCheckState(Qt.CheckState.Unchecked)


def close_browsers() -> None:
    for window in list(win.windows.values()):
        window.close()
    win.windows.clear()
    settle(400)


def session_records(records) -> list:
    """What Launch session opens for a municipality: its BPLO, Treasury and
    Level 2 logins - the ones that have a link (Admin is not part of it)."""
    by_category: dict[str, LoginRecord] = {}
    for record in records:
        by_category.setdefault(record.category, record)
    trio = [by_category.get(c) for c in ("BPLO", "Treasury", "Level 2 Support")]
    return [r for r in trio if r is not None and r.link]


def check_frames(label: str, records) -> dict:
    """Launch (the handler behind the Launch session button) and inspect."""
    win._launch_selected()
    settle(2500)
    plan = plan_layout(session_records(records), [available])
    check(f"{label}: {len(plan)} window(s) opened", len(win.windows) == len(plan),
          f"{len(win.windows)} opened, status={win.statusBar().currentMessage()!r}")
    for record, mode, _screen, slot in plan:
        window = win.windows.get(record.id)
        if window is None:
            check(f"{label}: a window opened for {record.category}", False)
            continue
        frame = window.frameGeometry()
        check(f"{label}: {record.category} title bar is on screen",
              frame.top() >= available.top(), f"frame top y={frame.top()} "
              f"(screen top y={available.top()})")
        check(f"{label}: {record.category} window fits its slot",
              slot.contains(frame), f"frame {frame.x()},{frame.y()} {frame.width()}x"
              f"{frame.height()} vs slot {slot.width()}x{slot.height()}")
        check(f"{label}: {record.category} is a normal (not maximized) window",
              not window.isMaximized() and mode == "geometry")
    return {record.category: win.windows[record.id].frameGeometry()
            for record in records if record.id in win.windows}


print("three logins: BPLO top-left, Treasury top-right, Level 2 across the bottom")
piat = [r for r in vault.records if r.municipality == "Piat"]
tick("Piat")
frames = check_frames("three", piat)
if len(frames) == 3:
    bplo_f, treas_f, l2_f = frames["BPLO"], frames["Treasury"], frames["Level 2 Support"]
    check("three: BPLO is left of Treasury",
          bplo_f.right() < treas_f.left(),
          f"BPLO right={bplo_f.right()} Treasury left={treas_f.left()}")
    check("three: Level 2 is below the other two",
          l2_f.top() > bplo_f.bottom() and l2_f.top() > treas_f.bottom(),
          f"L2 top={l2_f.top()} BPLO bottom={bplo_f.bottom()} "
          f"Treasury bottom={treas_f.bottom()}")
    # No window hidden behind another: the three tile the screen.
    for a, b in (("BPLO", "Treasury"), ("BPLO", "Level 2 Support"),
                 ("Treasury", "Level 2 Support")):
        check(f"three: {a} and {b} do not overlap",
              not frames[a].intersects(frames[b]),
              f"{a}={frames[a].getRect()} {b}={frames[b].getRect()}")
    check("three: Level 2 spans the full width",
          l2_f.left() <= available.left() and l2_f.right() >= available.right(),
          f"L2={l2_f.getRect()}")
shot = app.primaryScreen().grabWindow(0, available.left(), available.top(),
                                       available.width(), available.height())
shot.save(os.path.join(here, "launch-three.png"))
close_browsers()
untick_all()

print("two logins: left / right halves")
santa = [r for r in vault.records if r.municipality == "Santa Ana"]
tick("Santa Ana")
frames = check_frames("two", santa)
if len(frames) == 2:
    check("two: BPLO is left of Treasury",
          frames["BPLO"].right() < frames["Treasury"].left(),
          f"BPLO right={frames['BPLO'].right()} Treasury left={frames['Treasury'].left()}")
    check("two: each is about half the screen",
          abs(frames["BPLO"].width() - frames["Treasury"].width()) <= 2
          and frames["BPLO"].width() >= available.width() * 0.45,
          f"BPLO w={frames['BPLO'].width()} Treasury w={frames['Treasury'].width()}")
close_browsers()
untick_all()

print("one login: maximized")
bplo = next(r for r in vault.records if r.municipality == "Piat" and r.category == "BPLO")
win._connect_by_id(bplo.id)  # the handler behind a row's login button
settle(2000)
single = win.windows.get(bplo.id)
check("one: a window opened", single is not None)
if single is not None:
    check("one: it is maximized", single.isMaximized())
    # A maximized window's frame sticks 8px past the screen on every side on
    # Windows 11 (invisible resize borders), so judge it by its page area: on
    # screen, starting below the title bar.
    page = single.geometry()
    check("one: title bar above the page, both on screen",
          available.contains(page) and 0 < page.top() - available.top() < 60,
          f"page {page.x()},{page.y()} {page.width()}x{page.height()} vs screen "
          f"{available.width()}x{available.height()}")
close_browsers()

win.close()
settle(300)
failed = [name for name, ok, _ in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
print("GUI LAUNCH PASS" if not failed else "GUI LAUNCH FAIL: " + "; ".join(failed))
sys.exit(1 if failed else 0)
