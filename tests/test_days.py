import json
from datetime import date
from pathlib import Path

import pytest

from pipeline.days import days_of, runs_on

CASES = json.loads(Path(__file__).with_name("day_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("text,want", CASES)
def test_days(text, want):
    got = days_of(text)
    assert (sorted(got) if got else None) == want


def test_a_sunday_offer_is_not_for_thursday():
    o = {"description_ar": "نحيفات بـ 16 ريال يوم الأحد"}
    assert not runs_on(o, date(2026, 12, 24)) and runs_on(o, date(2026, 12, 27))
