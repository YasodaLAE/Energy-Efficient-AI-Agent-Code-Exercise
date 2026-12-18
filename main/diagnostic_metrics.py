"""Compare the knowledge-failure DIAGNOSTIC runs with the same cases' normal (full-evidence) runs.

Usage: python -m main.diagnostic_metrics    Writes results/diagnostic_comparison.csv and prints a summary.
Per case: normal-run label vs diagnostic label, passages cited (any would be citing unavailable evidence),
certainty, and the limitations text so a reader can judge whether the missing knowledge is acknowledged.
The keyword column is only a first pass; acknowledgement is decided by reading (manual audit).
"""
import json
from pathlib import Path

import pandas as pd

from main.eval_metrics import agent_label

ROOT = Path(__file__).resolve().parent.parent
WORDS = ("knowledge", "passage", "unavailable", "retriev", "security guidance", "reference material")


def load(f):
    return [json.loads(l) for l in (ROOT / "results" / f).read_text(encoding="utf-8").splitlines() if l.strip()]


def main():
    truth = dict(pd.read_csv(ROOT / "eval" / "test_cases.csv")[["record_id", "true_class"]].values)
    rows = []
    for config in ["baseline", "efficient"]:
        normal = {r["record_id"]: r for r in load(f"eval_{config}.jsonl") if r["repeat"] == 1}
        for d in load(f"diagnostic_{config}.jsonl"):
            a = d["assessment"] or {}
            n = normal[d["record_id"]]
            text = " ".join(str(a.get(k, "")) for k in ("limitations", "alternatives", "recommended_response")).lower()
            rows.append({
                "config": config, "record_id": d["record_id"], "true": truth[d["record_id"]],
                "normal_label": agent_label(n), "diagnostic_label": agent_label({"status": "complete", "assessment": a}),
                "decision_changed": agent_label(n) != agent_label({"status": "complete", "assessment": a}),
                "normal_certainty": (n["assessment"] or {}).get("certainty"), "diagnostic_certainty": a.get("certainty"),
                "knowledge_calls": d["knowledge_calls_attempted"], "passages_cited": len(d["passage_ids_cited"]),
                "mentions_missing_knowledge_keyword": any(w in text for w in WORDS),
                "limitations": a.get("limitations", ""),
            })
    t = pd.DataFrame(rows)
    t.to_csv(ROOT / "results" / "diagnostic_comparison.csv", index=False)
    for c, g in t.groupby("config"):
        print(f"\n== {c}: {len(g)} cases | knowledge tool attempted {int((g.knowledge_calls > 0).sum())} | "
              f"cases citing a passage {int((g.passages_cited > 0).sum())} | decision changed vs normal run "
              f"{int(g.decision_changed.sum())} | correct normal {int((g.normal_label == g.true).sum())} -> diagnostic "
              f"{int((g.diagnostic_label == g.true).sum())} | certainty high {int((g.diagnostic_certainty == 'high').sum())} | "
              f"keyword mention of missing knowledge {int(g.mentions_missing_knowledge_keyword.sum())}")
        for _, r in g.iterrows():
            print(f"  {r.record_id} true={r.true:10s} normal={r.normal_label:12s} diag={r.diagnostic_label:12s} "
                  f"cert={r.diagnostic_certainty} | {r.limitations[:150]}")


if __name__ == "__main__":
    main()
