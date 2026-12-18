"""Run the development cases on several local models and prompt versions; one JSON line per (model, prompt, case).

Usage:  python -m main.compare_models --prompts v1,v2,v3 qwen3:1.7b qwen2.5:3b ...

Development cases come from the VALIDATION split (eval/dev_cases.csv); the test set is not used here.
Resumable: (model, prompt, case) triples already in the results file are skipped, so after a crash or
reboot the same command continues where it stopped. Each model is unloaded after its cases (7.7 GB laptop).
"""
import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from main import harness as h
from main.resources import PeakMemory
from main.validate import validate

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "dev_comparison.jsonl"
CASES = pd.read_csv(ROOT / "eval" / "dev_cases.csv")["record_id"].tolist()


def done_keys():
    keys = set()
    if OUT.exists():
        for n, line in enumerate(OUT.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                print(f"line {n} is damaged (likely cut off by a restart); that case will be rerun")
                continue
            keys.add((r["model"], r["prompt_version"], r["record_id"]))
    return keys


def main(models, prompts):
    OUT.parent.mkdir(exist_ok=True)
    done = done_keys()
    for m in models:
        think = False if m.startswith("qwen3") else None
        for pv in prompts:
            for rid in CASES:
                if (m, pv, rid) in done:
                    print("skip (already done):", m, pv, rid)
                    continue
                t0 = time.perf_counter()
                with PeakMemory() as pm:
                    out = h.investigate(rid, model=m, think=think, prompt_version=pv)
                out.update(pm.result())
                check = validate(out["trace_file"])
                out["validation"] = {"valid": check["valid"], "n_problems": len(check["problems"]),
                                     "problems": check["problems"], "notes": check["notes"]}
                out["think"] = think
                out["total_seconds"] = round(time.perf_counter() - t0, 1)
                out["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                with OUT.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(out, default=str) + "\n")
                    f.flush()
                    os.fsync(f.fileno())
                llm = out["llm_calls"]
                a = out["assessment"] or {}
                print(f"{m} {pv} {rid}: {out['status']}, {out['total_seconds']} s, "
                      f"tokens {sum((x['prompt_tokens'] or 0) + (x['output_tokens'] or 0) for x in llm)}, "
                      f"peak {out['peak_ollama_rss_mb']} MB -> {a.get('decision')} {a.get('suspected_class')} {a.get('certainty')} | validator problems {len(check['problems'])}",
                      flush=True)
        h.ollama.generate(model=m, keep_alive=0)  # unload before the next model


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompts", default=h.PROMPT_VERSION)
    ap.add_argument("models", nargs="+")
    args = ap.parse_args()
    main(args.models, args.prompts.split(","))
