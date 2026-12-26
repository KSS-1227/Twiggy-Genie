from datetime import UTC, datetime

import pytest

from app.services.delivery import IST, haversine, is_open, travel_minutes


def test_distance_and_ceiling():
    assert haversine((0, 0), (0, 0)) == 0
    assert haversine((0, 179.5), (0, -179.5)) == pytest.approx(111.195, abs=0.001)
    assert haversine((0, 0), (0, 180)) == pytest.approx(20015.09, abs=0.01)
    assert travel_minutes(8, 24) == 20
    assert travel_minutes(8.01, 24) == 21


@pytest.mark.parametrize(
    ("hour", "opened"), [(21, False), (22, True), (0, True), (1, True), (2, False)]
)
def test_overnight_in_india(hour, opened):
    instant = datetime(2026, 1, 1, hour, tzinfo=IST).astimezone(UTC)
    hours = {"open": "22:00", "close": "02:00"}
    assert is_open(True, hours, instant) == opened
    assert not is_open(False, hours, instant)
    assert not is_open(True, {"open": "invalid"}, instant)
    assert is_open(True, None, instant)


def test_testing_override_only_skips_schedule():
    instant = datetime(2026, 1, 1, 5, tzinfo=IST)
    hours = {"open": "10:00", "close": "23:00"}
    assert not is_open(True, hours, instant)
    assert is_open(True, hours, instant, ignore_hours=True)
    assert not is_open(False, hours, instant, ignore_hours=True)
    assert not is_open(True, {"open": "invalid"}, instant, ignore_hours=True)
