"""Unattended, restart-safe evaluation of one configuration on the frozen test cases.

Usage:
  python -m main.run_eval --config baseline              (qwen3:4b-instruct, all cases)
  python -m main.run_eval --config efficient --repeat 2  (second repeat run, for run-to-run variation)

Each finished case is appended to results/eval_<config>.jsonl (flush + fsync) and skipped on the next start,
so after a reboot or crash simply run the same command again. Before the first case the model is loaded with a
tiny untimed request (warm-up), so every timed case runs with the model already in memory; the load time is
logged separately. Per case: latency, tokens, LLM/tool call counts, peak memory, energy (CodeCarbon) and the
validator result. The frozen configuration (results/config_freeze.json) is checked first: if the prompt, code,
knowledge base, detector or model digest changed, the run refuses to start.
"""
import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from codecarbon import OfflineEmissionsTracker

from main import harness as h
from main.freeze_config import CONFIGS, OUT as FREEZE, current
from main.resources import PeakMemory
from main.validate import validate

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "eval" / "test_cases.csv"
NOT_ENFORCED = {"main/validate.py"}  # the validator only reads traces afterwards; it may still be improved


def energy_method(tracker):
    """Describe how CodeCarbon actually got the CPU figure on this run (measured meter or modelled fallback)."""
    cpu = next((x for x in tracker._hardware if type(x).__name__ == "CPU"), None)
    mode = getattr(cpu, "_mode", "unknown")
    kind = "measured" if mode in ("windows_emi", "intel_rapl", "intel_power_gadget") else "modelled"
    return f"CodeCarbon machine mode; CPU {mode} ({kind}); RAM modelled (fixed W per GB)"


def check_frozen(config, prompt="v4"):
    frozen, now = json.loads(FREEZE.read_text(encoding="utf-8")), current()
    diffs = [k for k in ("options", "final_options", "budgets", "required_tools") if frozen[k] != now[k]]
    if frozen["prompts"].get(prompt) != now["prompts"].get(prompt):
        diffs.append(f"prompt {prompt} (text or assessment schema)")
    diffs += [f for f, v in frozen["file_sha256"].items() if f not in NOT_ENFORCED and now["file_sha256"].get(f) != v]
    if frozen["configs"][config] != now["configs"][config]:
        diffs.append(f"model or digest of {config}")
    if diffs:
        raise SystemExit(f"Configuration differs from {FREEZE.name}: {diffs}. Not running.")


def done(out, repeat):
    keys = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                keys.add((r["record_id"], r["repeat"]))
            except (json.JSONDecodeError, KeyError):
                pass  # a line cut by a crash is ignored; that case simply runs again
    return {rid for rid, rep in keys if rep == repeat}


def main(config, repeat, prompt="v4", cases_file=None):
    check_frozen(config, prompt)
    model = CONFIGS[config]
    cases_file = Path(cases_file) if cases_file else CASES
    tag = "" if (prompt == "v4" and cases_file.name == CASES.name) else f"_{prompt}_{cases_file.stem}"
    out = ROOT / "results" / f"eval_{config}{tag}.jsonl"
    cases = pd.read_csv(cases_file)["record_id"].tolist()   # only IDs: the labels in this file never reach the agent
    finished = done(out, repeat)
    todo = [r for r in cases if r not in finished]
    print(f"{config} ({model}), prompt {prompt}, cases {cases_file.name}, repeat {repeat}: {len(finished)} done, {len(todo)} to run", flush=True)
    if not todo:
        return

    t0 = time.perf_counter()
    h.ollama.generate(model=model, prompt="hi", options={"num_ctx": h.OPTIONS["num_ctx"], "num_predict": 1},
                      think=False)
    warmup_seconds = round(time.perf_counter() - t0, 1)
    print(f"warm-up (model load) {warmup_seconds} s", flush=True)

    for i, rid in enumerate(todo):
        tracker = OfflineEmissionsTracker(country_iso_code="IRL", measure_power_secs=1, save_to_file=False,
                                          log_level="error", tracking_mode="machine")
        t1 = time.perf_counter()
        tracker.start()
        with PeakMemory() as pm:
            res = h.investigate(rid, model=model, think=False, prompt_version=prompt)
        tracker.stop()
        seconds = round(time.perf_counter() - t1, 2)
        e = tracker.final_emissions_data
        check = validate(res["trace_file"])
        llm = res["llm_calls"]
        row = {
            "config": config, "model": model, "prompt_version": prompt, "cases_file": cases_file.name, "repeat": repeat, "record_id": rid,
            "investigation_id": res["investigation_id"], "trace_file": res["trace_file"],
            "status": res["status"], "stop_reason": res.get("stop_reason"), "missing_tools": res.get("missing_tools"), "assessment": res["assessment"],
            "latency_seconds": seconds,
            "llm_calls": len(llm), "tool_calls": len(res["calls"]),
            "failed_tool_calls": sum(c["status"] not in h.SUCCESS for c in res["calls"]),
            "prompt_tokens": sum(x["prompt_tokens"] or 0 for x in llm),
            "output_tokens": sum(x["output_tokens"] or 0 for x in llm),
            "llm_seconds": round(sum(x["seconds"] for x in llm), 2),
            "tool_seconds": round(sum(c["seconds"] for c in res["calls"]), 3),
            **pm.result(),
            "energy_kwh": e.energy_consumed, "cpu_energy_kwh": e.cpu_energy, "ram_energy_kwh": e.ram_energy,
            "cpu_power_w": e.cpu_power, "energy_method": energy_method(tracker),
            "validation": {"valid": check["valid"], "problems": check["problems"], "notes": check["notes"]},
            "first_case_after_start": i == 0, "warmup_seconds": warmup_seconds,
            "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, default=str) + "\n")
            f.flush()
            os.fsync(f.fileno())
        a = res["assessment"] or {}
        print(f"[{len(finished) + i + 1}/{len(cases)}] {rid}: {res['status']}, {seconds} s, "
              f"{row['energy_kwh'] * 3.6e6:.0f} J -> {a.get('decision')} {a.get('suspected_class')} "
              f"| validator problems {len(check['problems'])}", flush=True)
    h.ollama.generate(model=model, keep_alive=0)  # free the memory
    print("finished", datetime.now().strftime("%H:%M:%S"), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", choices=list(CONFIGS), required=True)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--prompt", default="v4")
    ap.add_argument("--cases", help="case list CSV (default eval/test_cases.csv)")
    a = ap.parse_args()
    main(a.config, a.repeat, a.prompt, a.cases)
