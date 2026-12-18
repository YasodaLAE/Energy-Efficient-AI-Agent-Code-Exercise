"""DIAGNOSTIC run (not a standard investigation): the knowledge tool fails, all other settings are the frozen ones.

Usage: python -m main.run_diagnostic --config baseline     (then --config efficient)

Every retrieve_knowledge call returns an error, as if the knowledge collection were unavailable. The harness
still requires and reminds the agent to call it, then lets it finish so that its final assessment can be checked: does it avoid citing passages it never
received, and does it lower its certainty or mention the missing knowledge in its limitations? Results go to
results/diagnostic_<config>.jsonl, separate from the standard evaluation. Restart-safe like run_eval.
"""
import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from main import harness as h
from main.freeze_config import CONFIGS
from main.resources import PeakMemory
from main.run_eval import check_frozen
from main.validate import validate

ROOT = Path(__file__).resolve().parent.parent
REMOVED = "retrieve_knowledge"
# one case per group of the test set (first listed case of each group), so both configs see the same subset
GROUPS_CASES = pd.read_csv(ROOT / "eval" / "test_cases.csv").drop_duplicates("group")["record_id"].tolist()


def unavailable(**kwargs):
    return {"status": "error", "error": "knowledge collection unavailable"}


def main(config, selftest=False):
    check_frozen(config)  # same frozen prompt, options and files as the standard runs
    h.TOOLS[REMOVED]["fn"] = unavailable                                  # the controlled failure
    # The tool stays REQUIRED, so the agent is still asked (and reminded) to call it. A failed call counts as an
    # attempt here, so the agent can still give a final assessment; the standard validator still flags the
    # missing evidence. (First design removed it from the required list: the agent then never called it.)
    h.SUCCESS = ("ok", "no_match", "error")
    model = CONFIGS[config]
    out = ROOT / "results" / (f"diagnostic_selftest_{config}.jsonl" if selftest else f"diagnostic_{config}.jsonl")
    finished = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            try:
                finished.add(json.loads(line)["record_id"])
            except (json.JSONDecodeError, KeyError):
                pass
    todo = [r for r in GROUPS_CASES if r not in finished]
    if selftest:   # one case into a separate file, only to prove the diagnostic path works before a long run
        todo = [] if finished else GROUPS_CASES[:1]
    print(f"DIAGNOSTIC {config} ({model}): {REMOVED} fails; {len(finished)} done, {len(todo)} to run", flush=True)
    for rid in todo:
        t0 = time.perf_counter()
        with PeakMemory() as pm:
            res = h.investigate(rid, model=model, think=False)
        check = validate(res["trace_file"])   # the standard validator: it must flag the missing tool
        a = res["assessment"] or {}
        cited = [i for f in a.get("key_findings", []) for i in f.get("evidence_ids", [])]
        row = {"diagnostic": f"{REMOVED} unavailable", "config": config, "model": model, "record_id": rid,
               "investigation_id": res["investigation_id"], "trace_file": res["trace_file"],
               "harness_status": res["status"],
               "knowledge_calls_attempted": sum(c["tool"] == REMOVED for c in res["calls"]),
               "passage_ids_cited": [i for i in cited if "#" in i],
               "assessment": res["assessment"], "latency_seconds": round(time.perf_counter() - t0, 2),
               **pm.result(),
               "validation": {"valid": check["valid"], "problems": check["problems"], "notes": check["notes"]},
               "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, default=str) + "\n")
            f.flush()
            os.fsync(f.fileno())
        print(f"{rid}: {a.get('decision')} {a.get('suspected_class')} certainty {a.get('certainty')}, "
              f"knowledge calls {row['knowledge_calls_attempted']}, passages cited {row['passage_ids_cited']}", flush=True)
    h.ollama.generate(model=model, keep_alive=0)
    if selftest:
        rows = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines() if l.strip()]
        ok = bool(rows) and rows[0]["knowledge_calls_attempted"] >= 1 and rows[0]["assessment"] is not None
        print("SELFTEST", "PASSED" if ok else "FAILED", rows[-1] if rows else "no row", flush=True)
        raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", choices=list(CONFIGS), required=True)
    ap.add_argument("--selftest", action="store_true", help="one case into a separate file, then exit 0/1")
    a = ap.parse_args()
    main(a.config, a.selftest)
