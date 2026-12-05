"""Window arrangement plans for launching 1-3 logins at once.

Pure geometry logic: given the records to launch and the available screen
rectangles, this returns per-window instructions. No widget code lives here,
so the plans are unit-testable without a display.

Rules (as agreed with the user, defaults where the spec was silent):
- 1 login: maximized on the main screen.
- 2 logins, one screen: split left/right halves.
- 2 logins, extended screen present: first on the main screen, second on the
  extended screen, each maximized.
- 3 logins, one screen: first top-left, second top-right (the top row takes
  58% of the height), third across the bottom. The three tile the screen.
- 3 logins, extended screen present: first fills the main screen; the extended
  screen shows second left and third right.
- Slots follow category: BPLO first, Treasury second, Level 2 last, regardless
  of tick order.
"""
from __future__ import annotations

from PySide6.QtCore import QRect

MAX_LAUNCH = 3

# Category keyword -> slot, so BPLO lands left, Treasury right, Level 2 below.
_SLOT_KEYWORDS = (("bplo", 0), ("treasur", 1), ("level", 2))

BOTTOM_SPLIT = 0.58  # top row height share when one login docks below


def slot_key(category: str, order: int) -> tuple[int, int]:
    name = (category or "").lower()
    for keyword, slot in _SLOT_KEYWORDS:
        if keyword in name:
            return (slot, order)
    return (len(_SLOT_KEYWORDS), order)


def plan_layout(records, screens: list[QRect]):
    """Plan for 1..MAX_LAUNCH records.

    Returns [(record, mode, screen_index, QRect|None)] where mode "maximize"
    fills the whole screen (rect is None) and mode "geometry" uses the rect.
    screens[0] is the main screen; screens[1], if present, is the extended one.
    """
    ordered = sorted(enumerate(records), key=lambda pair: slot_key(pair[1].category, pair[0]))
    picked = [record for _, record in ordered][:MAX_LAUNCH]
    main = screens[0]
    extended = screens[1] if len(screens) > 1 else None

    plan = []
    if len(picked) == 1:
        plan.append((picked[0], "maximize", 0, None))
    elif len(picked) == 2:
        if extended is not None:
            plan.append((picked[0], "maximize", 0, None))
            plan.append((picked[1], "maximize", 1, None))
        else:
            plan.append((picked[0], "geometry", 0, _left_half(main)))
            plan.append((picked[1], "geometry", 0, _right_half(main)))
    else:
        if extended is not None:
            plan.append((picked[0], "maximize", 0, None))
            plan.append((picked[1], "geometry", 1, _left_half(extended)))
            plan.append((picked[2], "geometry", 1, _right_half(extended)))
        else:
            # Top row (BPLO left, Treasury right) above the bottom strip, so
            # the three windows tile the screen instead of covering each other.
            top = _top_row_height(main)
            plan.append((picked[0], "geometry", 0, _left_half(main, top)))
            plan.append((picked[1], "geometry", 0, _right_half(main, top)))
            plan.append((picked[2], "geometry", 0, _bottom_strip(main)))
    return plan


def _top_row_height(screen: QRect) -> int:
    return int(screen.height() * BOTTOM_SPLIT)


def _left_half(screen: QRect, height: int | None = None) -> QRect:
    half = screen.width() // 2
    return QRect(screen.left(), screen.top(), half, height or screen.height())


def _right_half(screen: QRect, height: int | None = None) -> QRect:
    half = screen.width() // 2
    return QRect(screen.left() + half, screen.top(),
                 screen.width() - half, height or screen.height())


def _bottom_strip(screen: QRect) -> QRect:
    top = screen.top() + _top_row_height(screen)
    return QRect(screen.left(), top, screen.width(), screen.bottom() - top + 1)
