# HAL Maintenance

Local maintenance history for Home Assistant. One configuration entry represents one filter, softener or other serviceable item. Each has a sensor, an event entity and a read-only calendar. A confirmation button provides a shortcut for the most common action. All equipment controls stay outside this integration.

## Installation

1. Back up your HA configuration. Extract the installation ZIP into the Home Assistant configuration directory. The resulting path inside an HA container is `/config/custom_components/hal_maintenance/manifest.json`. When installing from source, copy just the `custom_components/hal_maintenance` directory to the equivalent location.
2. Restart Home Assistant. Open **Settings → Devices & services → Add integration → HAL Maintenance**.
3. Add each item separately. A typical setup has Water filter 1, Water filter 2, Water filter 3 and Water softener. Choose a distinct initial name. HA derives the permanent equipment ID from it. Copy the exact ID from the sensor's `equipment` attribute for actions.
4. For a filter, configure a lifetime in whole days, a rated volume in litres with a cumulative water sensor, or both. Use the actual cartridge specifications. Share the meter across filters only if that water actually passes through each filter. A flow rate in L/min cannot serve as a cumulative meter.
5. For a softener, optionally set the fixed weight added per refill. Leaving it blank hides the shortcut button. The record action still accepts arbitrary positive weights.
6. Record the actual installation via **Developer tools → Actions → HAL Maintenance → Record maintenance**. No invented baseline is created at setup. Use **Configure** to change the model, limits or sensor. Current limits apply to the active estimate, while past records retain their original settings.

English and Croatian setup and action labels are included. Action identifiers and machine-readable statuses are stable across languages. Tested against Home Assistant Core 2026.12.2 on Python 3.14. A live site, HACS distribution and hardware are outside the automated test environment.

## Recording service

Press a shortcut once to arm it, then again after at least two seconds and before 30 seconds elapse. A single tap does not record an action. Buttons log replacement for a filter, a fixed refill for a softener and service for other equipment. The button timestamp indicates a press. The maintenance event confirms the saved record.

The following examples use synthetic data. Use the **Actions** editor for other actions, variable quantities and historic records. The record and history actions use HA's admin service checks. Buttons use normal entity permissions.

```yaml
action: hal_maintenance.record
data:
  equipment: water_filter_1
  action: installed
  occurred_at: "2026-09-10T09:00:00+02:00"
  meter_m3: 165.82
  confirm: true
```

For a current replacement, omit both time and reading to capture the current cumulative meter. The integration accepts m³, m3, L and l. If the meter is unavailable or the event is backdated, provide the original reading in m³ when tracking capacity. Naive times are local to HA. Use an explicit UTC offset at daylight saving transitions.

```yaml
action: hal_maintenance.record
data:
  equipment: water_softener
  action: salt_refilled
  salt_kg: 25
  note: "One bag"
  confirm: true
```

```yaml
action: hal_maintenance.history
data:
  equipment: water_filter_1
response_variable: filter_history
```

History returns a `records` array ordered by actual service time. The response variable is useful in scripts. Each record has a unique ID, occurrence and recording timestamps, model, action and note. Calendar entries last one minute for display and can be overlaid in HA. The event entity fires on a new successful write, including a backfill, and carries the original occurrence time. Reloading does not replay old events. Avoid secrets in notes, since calendar and event viewers can see them.

## Sensor semantics

| Item | Primary value | Extra information |
| --- | --- | --- |
| Filter | Life used in percent | Age, volume, remaining days and litres, limits, meter quality and replacement count |
| Softener | Last recorded action | Last refill time and weight, total recorded kg |
| Other equipment | Last recorded action | Service time and count |

Only `installed` and `replaced` establish a filter baseline. `cleaned`, `inspected` and `serviced` leave it intact. `salt_refilled` is exclusive to softeners. The filter percentage is the larger of elapsed local calendar days divided by lifetime and litres since installation divided by capacity, multiplied by 100. Status changes to `warning` at 80%, `critical` at 95% and `overdue` at 100%. There is no upper clamp on the primary value.

A missing baseline, unavailable meter, changed meter ID or value below the baseline gives an unknown percentage for volume-dependent filters. A known age warning still appears in the status attribute. Restore continuity upstream if a meter is replaced or reset. The calculation does not reconstruct missing consumption. Salt totals measure recorded additions only. The integration has no Bosch cloud dependency, no MQTT publisher and no valve commands.

## Persistence and backup

HA Store keeps a private, versioned journal per equipment ID in `.storage/hal_maintenance.<equipment_id>`. Recorder retention and entity history have no effect on these records. Writes are serialized per item, use atomic replacement and are read back before events are emitted. If verification fails, inspect history and reload before retrying. Each successful action appends one record. Repeating a service call appends another. There is no in-place edit or deletion action in this version.

Keep regular backups of the HA configuration including hidden `.storage` files on separate storage. Removing the integration entry intentionally retains the journal. Re-adding the same equipment ID and type reopens that history. Choose a different ID for unrelated equipment. Keep this data out of Git. Restoring a backup is necessary if the underlying storage is lost.

## Development

Use Python 3.14 in an isolated environment.

```sh
python -m pip install -r requirements-test.txt
ruff check .
ruff format --check .
python -m pytest -q --cov=custom_components.hal_maintenance --cov-report=term-missing --cov-fail-under=90
python tools/package.py
```

Tests use real HA Core objects, registries, configuration flows, storage and calendar services with a temporary configuration directory. Network adapters are stubbed. No external HA server or real equipment is needed. CI builds a manual installation archive under `dist/`.
