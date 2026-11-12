from datetime import date

import pytest

from hirejutsu.followups import working_days_after


@pytest.mark.parametrize("day, count, expected", [
    (date(2026, 11, 2), 6, date(2026, 11, 10)),
    (date(2026, 11, 6), 1, date(2026, 11, 9)),
    (date(2026, 11, 7), 1, date(2026, 11, 9)),
    (date(2026, 11, 5), 0, date(2026, 11, 5)),
])
def test_saturday_and_sunday_are_not_working_days(day, count, expected):
    assert working_days_after(day, count) == expected
