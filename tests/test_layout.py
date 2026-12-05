"""Layout plan tests: window arrangement for 1-3 logins across 1-2 screens.

Pure logic, no display needed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QRect

from app.layout import plan_layout
from app.models import LoginRecord

MAIN = QRect(0, 0, 1920, 1040)      # 1920x1080 minus taskbar
EXT = QRect(1920, 0, 2560, 1390)    # a bigger second monitor


def rec(name: str, category: str) -> LoginRecord:
    return LoginRecord(name=name, link="https://x.example", category=category)


def main() -> None:
    bplo, treas, l2 = rec("BPLO", "BPLO"), rec("Treasury", "Treasury"), rec("L2", "Level 2 Support")

    # 1 login: maximized on the main screen
    plan = plan_layout([bplo], [MAIN])
    assert len(plan) == 1 and plan[0][1] == "maximize" and plan[0][2] == 0 and plan[0][3] is None

    # 2 logins, one screen: left/right halves
    plan = plan_layout([bplo, treas], [MAIN])
    left, right = plan[0][3], plan[1][3]
    assert plan[0][1] == plan[1][1] == "geometry"
    assert left == QRect(0, 0, 960, 1040) and right == QRect(960, 0, 960, 1040)

    # 2 logins, extended screen: first on main, second on extended, each maximized
    plan = plan_layout([bplo, treas], [MAIN, EXT])
    assert plan[0][1] == "maximize" and plan[0][2] == 0
    assert plan[1][1] == "maximize" and plan[1][2] == 1

    # 3 logins, one screen: BPLO top-left, Treasury top-right (top row = 58% of
    # the height), Level 2 across the bottom - tiling the screen, no overlaps
    plan = plan_layout([bplo, treas, l2], [MAIN])
    top = int(1040 * 0.58)  # 603
    assert plan[0][3] == QRect(0, 0, 960, top)
    assert plan[1][3] == QRect(960, 0, 960, top)
    assert plan[2][3] == QRect(0, top, 1920, 1040 - top)
    slots = [entry[3] for entry in plan]
    for i in range(len(slots)):
        for j in range(i + 1, len(slots)):
            assert not slots[i].intersects(slots[j]), f"slots {i} and {j} overlap"
    # ... and together they still cover the whole screen
    assert sum(s.width() * s.height() for s in slots) == MAIN.width() * MAIN.height()

    # 3 logins, extended screen: BPLO fills main; Treasury left + Level 2 right there
    plan = plan_layout([bplo, treas, l2], [MAIN, EXT])
    assert plan[0][1] == "maximize" and plan[0][2] == 0
    assert plan[1][2] == 1 and plan[1][3] == QRect(1920, 0, 1280, 1390)
    assert plan[2][2] == 1 and plan[2][3] == QRect(3200, 0, 1280, 1390)

    # Slots follow category even when the tick order differs:
    # Level 2 ticked first still ends up in its slot.
    plan = plan_layout([l2, bplo], [MAIN, EXT])
    assert plan[0][0] is bplo and plan[1][0] is l2
    plan = plan_layout([l2, treas], [MAIN])
    assert plan[0][0] is treas and plan[1][0] is l2

    print("LAYOUT TESTS PASS")


if __name__ == "__main__":
    main()
