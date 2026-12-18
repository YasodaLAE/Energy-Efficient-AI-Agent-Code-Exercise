"""Pre-registered decision: is prompt v5 clearly better than v4 on the 8 DEVELOPMENT cases?

Usage: python -m main.v5_gate      exit code 0 = adopt v5 for a post-hoc run on fresh test cases, 2 = do not.
Rule (written down before the v5 development results were seen, 2026-12-13 21:25):
  adopt v5 only if, over both models together,
    (1) v5 has at least 2 more correct decisions than v4 (abstain / no answer = wrong), AND
    (2) neither model has fewer correct decisions with v5 than with v4, AND
    (3) v5 has no more validator problems in total than v4 (same, current validator for both).
Uses development labels only (eval/dev_cases.csv); the test set is not touched. Writes results/v5_gate.json.
"""
import json
from pathlib import Path

import pandas as pd

from main.validate import validate

ROOT = Path(__file__).resolve().parent.parent
MODELS = ["qwen3:1.7b", "qwen3:4b-instruct-2507-q4_K_M"]


def label(a):
    if not a or "decision" not in a:
        return "no_answer"
    if a["decision"] == "benign":
        return "benign"
    return a.get("suspected_class") if a["decision"] == "attack" else "abstain"


def main():
    truth = dict(pd.read_csv(ROOT / "eval" / "dev_cases.csv")[["record_id", "true_class"]].values)
    rows = [json.loads(l) for l in (ROOT / "results" / "dev_comparison.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    score = {}
    for m in MODELS:
        for pv in ["v4", "v5"]:
            rs = {r["record_id"]: r for r in rows if r["model"] == m and r["prompt_version"] == pv}  # last run wins
            if set(rs) != set(truth):
                raise SystemExit(f"missing development runs for {m} {pv}: {sorted(set(truth) - set(rs))}")
            score[(m, pv)] = {"correct": sum(label(r["assessment"]) == truth[k] for k, r in rs.items()),
                              "validator_problems": sum(len(validate(r["trace_file"])["problems"]) for r in rs.values())}
    tot = {pv: {k: sum(score[(m, pv)][k] for m in MODELS) for k in ("correct", "validator_problems")} for pv in ["v4", "v5"]}
    rule = {"(1) v5 correct >= v4 correct + 2": tot["v5"]["correct"] >= tot["v4"]["correct"] + 2,
            "(2) no model worse": all(score[(m, "v5")]["correct"] >= score[(m, "v4")]["correct"] for m in MODELS),
            "(3) v5 validator problems <= v4": tot["v5"]["validator_problems"] <= tot["v4"]["validator_problems"]}
    adopt = all(rule.values())
    out = {"per_model": {f"{m} {pv}": v for (m, pv), v in score.items()}, "totals": tot, "rule": rule, "adopt_v5": adopt}
    (ROOT / "results" / "v5_gate.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    raise SystemExit(0 if adopt else 2)


if __name__ == "__main__":
    main()
