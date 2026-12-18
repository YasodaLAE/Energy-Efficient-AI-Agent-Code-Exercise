"""Measure the laptop's background power for 60 s with no model running (context for the per-case energy figures).

Usage: python -m main.idle_power      Appends one line to results/idle_power.jsonl.
Energy in run_eval is measured for the whole machine, so it includes this background load; it is reported
next to the results as context, not subtracted.
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from codecarbon import OfflineEmissionsTracker

from main.run_eval import energy_method

OUT = Path(__file__).resolve().parent.parent / "results" / "idle_power.jsonl"

if __name__ == "__main__":
    t = OfflineEmissionsTracker(country_iso_code="IRL", measure_power_secs=1, save_to_file=False,
                                log_level="error", tracking_mode="machine")
    t.start()
    time.sleep(60)
    t.stop()
    e = t.final_emissions_data
    row = {"measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seconds": round(e.duration, 1),
           "energy_kwh": e.energy_consumed, "avg_power_w": round(e.energy_consumed * 3.6e6 / e.duration, 2),
           "cpu_power_w": e.cpu_power, "ram_power_w": e.ram_power, "method": energy_method(t)}
    with OUT.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    print(row)
