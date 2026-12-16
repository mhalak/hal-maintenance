"""Equipment records and usage calculations. All persisted instants are UTC."""

from datetime import UTC, datetime
from math import isfinite
from uuid import uuid4

ACTIONS = {
    "filter": ("installed", "replaced", "cleaned", "inspected", "serviced"),
    "softener": ("installed", "salt_refilled", "cleaned", "inspected", "serviced"),
    "equipment": ("installed", "replaced", "cleaned", "inspected", "serviced"),
}
BASELINE = ("installed", "replaced")


def meter_value(raw, unit):
    """Reject rates and missing units. Zero is a valid cumulative reading."""
    try:
        n = float(raw)
    except ValueError, TypeError:
        return None
    if not isfinite(n) or n < 0:
        return None
    if unit in ("m³", "m3"):
        return n
    return n / 1000 if unit in ("L", "l") else None


def make_record(cfg, data, now, current):
    kind = cfg["kind"]
    action = data["action"]
    if action not in ACTIONS[kind]:
        raise ValueError("This action does not apply to the selected equipment.")
    at = data.get("occurred_at") or now
    if at.tzinfo is None or at > now:
        raise ValueError("Supply a past time with a valid time zone.")
    record = {
        "id": uuid4().hex,
        "action": action,
        "occurred_at": at.astimezone(UTC).isoformat(timespec="microseconds"),
        "recorded_at": now.astimezone(UTC).isoformat(timespec="microseconds"),
        "model": cfg.get("model", ""),
        "note": data.get("note", ""),
    }
    if action == "salt_refilled":
        kg = data.get("salt_kg")
        if kg is None or not isfinite(kg) or kg <= 0:
            raise ValueError("Enter a positive salt weight in kg.")
        record["salt_kg"] = kg
    elif "salt_kg" in data:
        raise ValueError("Salt weight only applies to refills.")
    if kind == "filter" and action in BASELINE:
        reading = data.get("meter_m3", None if "occurred_at" in data else current)
        if reading is None and cfg.get("capacity_l"):
            raise ValueError(
                "Enter the meter reading at the time of this change in m³."
            )
        if reading is not None and (not isfinite(reading) or reading < 0):
            raise ValueError("Invalid water meter reading.")
        record.update(
            meter_m3=reading,
            capacity_l=cfg.get("capacity_l"),
            days=cfg.get("days"),
            meter=cfg.get("meter"),
        )
    elif "meter_m3" in data:
        raise ValueError(
            "Meter readings apply only to filter installation or replacement."
        )
    return record


def snapshot(cfg, records, now, current):
    """Use service time, not insertion order. Do not treat unknown volume as zero."""
    last = records[-1] if records else {}
    result = {
        "model": cfg.get("model"),
        "last_action": last.get("action"),
        "last_service": last.get("occurred_at"),
        "service_count": len(records),
        "value": None,
    }
    if cfg["kind"] != "filter":
        result["value"] = last.get("action")
        if cfg["kind"] == "softener":
            bags = [r for r in records if r["action"] == "salt_refilled"]
            result.update(
                total_salt_kg=round(sum(r["salt_kg"] for r in bags), 3),
                last_refill=bags[-1]["occurred_at"] if bags else None,
                last_refill_kg=bags[-1]["salt_kg"] if bags else None,
            )
        return result

    base = next((r for r in reversed(records) if r["action"] in BASELINE), None)
    cap, limit = cfg.get("capacity_l"), cfg.get("days")
    result.update(
        status="unknown",
        capacity_l=cap,
        lifetime_days=limit,
        replacements=sum(r["action"] == "replaced" for r in records),
    )
    if not base:
        return result
    at = datetime.fromisoformat(base["occurred_at"])
    age = max(0, (now.date() - at.astimezone(now.tzinfo).date()).days)
    reading = base.get("meter_m3")
    used = None
    quality = "disabled"
    if cap:
        if current is None or reading is None:
            quality = "missing"
        elif cfg.get("meter") != base.get("meter"):
            quality = "source_changed"
        elif current < reading:
            quality = "below_baseline"
        else:
            quality = "ok"
            used = round((current - reading) * 1000, 6)
    vol = used * 100 / cap if used is not None else None
    time = age * 100 / limit if limit else None
    result.update(
        installed=base["occurred_at"],
        age_days=age,
        meter_at_installation=reading,
        consumed_l=used,
        meter_quality=quality,
        remaining_l=max(0, cap - used) if used is not None else None,
        remaining_days=max(0, limit - age) if limit else None,
        volume_usage=round(vol, 2) if vol is not None else None,
        time_usage=round(time, 2) if time is not None else None,
    )
    pct = max((v for v in (time, vol) if v is not None), default=None)
    if pct is None:
        return result
    complete = not cap or used is not None
    result["status"] = (
        "overdue"
        if pct >= 100
        else "critical"
        if pct >= 95
        else "warning"
        if pct >= 80
        else "ok"
        if complete
        else "unknown"
    )
    if complete:
        result["value"] = round(pct, 2)
    return result
