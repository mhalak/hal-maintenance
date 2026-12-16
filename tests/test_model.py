from datetime import UTC, datetime, timedelta

import pytest

from custom_components.hal_maintenance.model import make_record, meter_value, snapshot

NOW = datetime(2026, 12, 16, 14, tzinfo=UTC)
CFG = dict(kind="filter", model="A", days=100, capacity_l=1000, meter="sensor.water")


def base(**changes):
    return make_record(CFG, {"action": "replaced", **changes}, NOW, 10)


@pytest.mark.parametrize(
    "val,unit,want",
    [
        ("0", "m³", 0),
        ("10", "L", 0.01),
        ("0.12", "m3", 0.12),
        ("unavailable", "m³", None),
        ("nan", "L", None),
        ("-1", "L", None),
        ("1", "L/min", None),
        ("inf", "m³", None),
    ],
)
def test_read(val, unit, want):
    assert meter_value(val, unit) == want


@pytest.mark.parametrize(
    "litres,status",
    [
        (0, "ok"),
        (799, "ok"),
        (800, "warning"),
        (950, "critical"),
        (1000, "overdue"),
        (1250, "overdue"),
    ],
)
def test_volume(litres, status):
    s = snapshot(CFG, [base()], NOW, 10 + litres / 1000)
    assert s["status"] == status
    assert s["value"] == litres / 10
    assert s["remaining_l"] == max(0, 1000 - litres)


def test_age_and_inspection():
    record = base()
    check = make_record(CFG, {"action": "inspected"}, NOW + timedelta(days=2), 10.1)
    s = snapshot(CFG, [record, check], NOW + timedelta(days=81), 10.1)
    assert s["value"] == 81 and s["remaining_days"] == 19
    assert s["replacements"] == 1 and s["last_action"] == "inspected"


def test_missing_and_reset():
    assert snapshot(CFG, [], NOW, 0)["value"] is None
    for bad in [None, 9]:
        s = snapshot(CFG, [base()], NOW, bad)
        assert s["value"] is None and s["status"] == "unknown"
        assert s["consumed_l"] is None
        assert (
            snapshot(CFG, [base()], NOW + timedelta(days=98), bad)["status"]
            == "critical"
        )
    with pytest.raises(ValueError):
        make_record(CFG, {"action": "replaced"}, NOW, None)


def test_old_and_salt():
    with pytest.raises(ValueError):
        base(occurred_at=NOW - timedelta(days=1))
    with pytest.raises(ValueError):
        base(occurred_at=NOW + timedelta(days=1))
    assert base(occurred_at=NOW - timedelta(days=1), meter_m3=0)["meter_m3"] == 0
    soft = {"kind": "softener", "model": "X"}
    for bad in [0, -1, None, float("inf")]:
        with pytest.raises(ValueError):
            make_record(soft, {"action": "salt_refilled", "salt_kg": bad}, NOW, None)
    a = make_record(soft, {"action": "salt_refilled", "salt_kg": 25}, NOW, None)
    assert snapshot(soft, [a], NOW, None)["total_salt_kg"] == 25
    with pytest.raises(ValueError):
        make_record(soft, {"action": "replaced"}, NOW, None)
