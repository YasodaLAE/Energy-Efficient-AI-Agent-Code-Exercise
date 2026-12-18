"""Pre-registered decision for prompt v6 on the 8 DEVELOPMENT cases (written before any v6 result existed).

Usage: python -m main.v6_gate    exit 0 = run the post-hoc fresh-case comparison, 2 = do not. Writes results/v6_gate.json.
Rule: v6 passes only if ALL hold:
  (1) for EACH model, v6 correct decisions >= v4 correct decisions (abstain / no answer = wrong);
  (2) for EACH model, alternatives are meaningful in >= 7 of 8 cases (at least 20 characters and not just
      "none", "insufficient_evidence", "no_match" or "n/a");
  (3) total validator problems v6 <= v4 (current validator for both).
"""
import json
from pathlib import Path

import pandas as pd

from main.v5_gate import MODELS, label
from main.validate import validate

ROOT = Path(__file__).resolve().parent.parent
EMPTY = {"", "none", "insufficient_evidence", "no_match", "n/a"}


def meaningful(a):
    alt = str((a or {}).get("alternatives", "")).strip()
    return len(alt) >= 20 and alt.lower().strip(". ") not in EMPTY


def main():
    truth = dict(pd.read_csv(ROOT / "eval" / "dev_cases.csv")[["record_id", "true_class"]].values)
    rows = [json.loads(l) for l in (ROOT / "results" / "dev_comparison.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    s = {}
    for m in MODELS:
        for pv in ["v4", "v6"]:
            rs = {r["record_id"]: r for r in rows if r["model"] == m and r["prompt_version"] == pv}
            if set(rs) != set(truth):
                raise SystemExit(f"missing development runs for {m} {pv}")
            s[(m, pv)] = {"correct": sum(label(r["assessment"]) == truth[k] for k, r in rs.items()),
                          "meaningful_alternatives": sum(meaningful(r["assessment"]) for r in rs.values()),
                          "validator_problems": sum(len(validate(r["trace_file"])["problems"]) for r in rs.values())}
    rule = {"(1) each model correct v6 >= v4": all(s[(m, "v6")]["correct"] >= s[(m, "v4")]["correct"] for m in MODELS),
            "(2) each model meaningful alternatives >= 7/8": all(s[(m, "v6")]["meaningful_alternatives"] >= 7 for m in MODELS),
            "(3) validator problems v6 <= v4": sum(s[(m, "v6")]["validator_problems"] for m in MODELS)
                                               <= sum(s[(m, "v4")]["validator_problems"] for m in MODELS)}
    out = {"per_model": {f"{m} {pv}": v for (m, pv), v in s.items()}, "rule": rule, "run_fresh_comparison": all(rule.values())}
    (ROOT / "results" / "v6_gate.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    raise SystemExit(0 if out["run_fresh_comparison"] else 2)


if __name__ == "__main__":
    main()
