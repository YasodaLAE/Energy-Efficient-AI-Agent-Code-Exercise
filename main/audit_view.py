"""Show one investigation for manual audit: each claim next to the exact evidence lines it cites.

Usage: python -m main.audit_view efficient R050704      (config, record ID; repeat-1 test run)
Also appends one empty row per finding to results/audit.csv (if not there yet) for the auditor to fill in.

AUDIT RULE (fixed before auditing): a finding is UNSUPPORTED if any of these holds:
  N  a number in the claim is not in, or contradicts, the cited evidence (incl. wrong direction, e.g. "above" when below)
  S  the claim contradicts the SHAP explanation (e.g. says a feature pushes towards the class when it pushes away)
  P  a cited passage does not describe the mechanism the claim uses it for
  I  the claim states something the cited evidence does not show at all (invented)
Case level, also judged: alternatives sensible (yes/no), uncertainty proportionate (yes/no).
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
AUDIT = ROOT / "results" / "audit.csv"
COLS = ["config", "record_id", "finding", "claim", "cited_ids", "N_numbers_ok", "S_agrees_with_shap",
        "P_passage_supports", "I_not_invented", "unsupported", "case_alternatives_ok", "case_uncertainty_ok", "note"]


def main(config, rid):
    row = next(json.loads(l) for l in (ROOT / "results" / f"eval_{config}.jsonl").read_text(encoding="utf-8").splitlines()
               if l.strip() and json.loads(l)["record_id"] == rid and json.loads(l)["repeat"] == 1)
    events = [json.loads(l) for l in Path(row["trace_file"]).read_text(encoding="utf-8").splitlines() if l.strip()]
    lines = {}
    for e in events:
        if e["event"] == "tool_call":
            for ln in e.get("shown_to_model", "").split("\n"):
                if ln.startswith("["):
                    lines[ln[1:ln.index("]")]] = ln
    a = row["assessment"]
    print(f"== {config} {rid} | {row['investigation_id']}")
    print("decision:", a["decision"], a["suspected_class"], "severity", a["severity"], "certainty", a["certainty"], "\n")
    for k, f in enumerate(a["key_findings"], 1):
        print(f"FINDING {k}: {f['claim']}")
        for i in f["evidence_ids"]:
            i = i.strip().strip("[]")
            print(f"    [{i}] ->", lines.get(i, "!! NOT SHOWN IN THIS RUN")[:400])
        print()
    shap = next((e["shown_to_model"] for e in events if e["event"] == "tool_call" and e["tool"] == "explain_prediction"
                 and e["status"] == "ok"), "")
    print("SHAP output shown to the agent:\n" + shap + "\n")
    print("ALTERNATIVES:", a["alternatives"], "\nLIMITATIONS:", a["limitations"], "\nRESPONSE:", a["recommended_response"])
    old = pd.read_csv(AUDIT) if AUDIT.exists() else pd.DataFrame(columns=COLS)
    if not ((old.config == config) & (old.record_id == rid)).any():
        new = pd.DataFrame([{"config": config, "record_id": rid, "finding": k, "claim": f["claim"],
                             "cited_ids": " ".join(f["evidence_ids"])} for k, f in enumerate(a["key_findings"], 1)],
                           columns=COLS)
        pd.concat([old, new]).to_csv(AUDIT, index=False)
        print(f"\nadded {len(new)} empty rows to {AUDIT.name} - fill in yes/no per column")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
