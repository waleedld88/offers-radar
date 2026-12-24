"""Which weekdays an offer runs on, when it says so. Same rules as daysOf() in dashboard/logic.js.

"16 riyals on Sunday" is no use on a Thursday, so the daily digest must not list it as today's deal.
"""
import re
from datetime import date

from pipeline.textnorm import norm_text

_NAMES = ["احد", "اثنين", "ثلاثاء", "اربعاء", "خميس", "جمعه", "سبت"]      # 0 = Sunday
_D = "(" + "|".join(_NAMES) + ")(?![ء-ي])"
_WHITE_FRIDAY = re.compile(r"الجمعه (البيضاء|السوداء|الصفراء)")
_EXCEPT = re.compile(rf"(عدا|باستثناء|ما ?عدا) (يوم |ايام |يومي )?ال{_D}")
_RANGE = re.compile(rf"ال{_D} ?(?:(?:الي|حتي|لغايه|-) ?(?:يوم )?ال|لل){_D}")
_UNTIL = re.compile(rf"(حتي|لغايه|ينتهي|تنتهي|الي) (يوم )?ال{_D}")
_ONE = re.compile(rf"(?:(?:^| )[بلو]?(?:يوم|يومي|ايام|عرض|عروض|كل) ?ال|(?<=[ء-ي]) ?و ?ال){_D}")


def days_of(text: str | None) -> set[int] | None:
    """Weekdays (0 = Sunday) the offer is limited to; None = no such limit."""
    t = _WHITE_FRIDAY.sub(" ", norm_text(text))
    if _EXCEPT.search(t):
        return None
    days: set[int] = set()

    def span(m):
        a, b = _NAMES.index(m[1]), _NAMES.index(m[2])
        days.update((a + i) % 7 for i in range((b - a) % 7 + 1))
        return " "
    t = _UNTIL.sub(" ", _RANGE.sub(span, t))
    found = [_NAMES.index(m[1]) for m in _ONE.finditer(t)]
    days.update(found)
    return days if 0 < len(days) < 7 else None


def runs_on(o: dict, day: date) -> bool:
    days = days_of(o.get("description_ar"))
    return days is None or (day.weekday() + 1) % 7 in days
