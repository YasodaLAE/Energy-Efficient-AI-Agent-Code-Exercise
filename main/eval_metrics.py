"""Metrics for the final test evaluation (run after run_eval). Labels are read here only, never by the agent.

Usage: python -m main.eval_metrics [--repeat 1]
Writes results/eval_metrics.json and results/eval_cases_table.csv and prints the summary.

Counting rules (stated in the report):
- agent label = "benign" for a benign decision, the suspected class for an attack decision ("attack-unspecified" if
  the class is none), "abstain" for insufficient_evidence, "no_answer" for incomplete / invalid / stopped runs.
- accuracy and macro F1 count abstain and no_answer as wrong (strict, over all cases); coverage and the accuracy
  on decided cases are reported next to them.
- false-positive rate = true-benign cases labelled as any attack / all true-benign cases.
- an evidence reference resolves if the cited ID was shown to the agent in that run (validator registry).
- a finding is unsupported if the validator reports any problem for it: it cites an ID never shown, cites only
  knowledge passages, contains a number absent from the evidence it cites, or misstates the detector.
  Assessment-level problems (class not described by any finding, inconsistent fields, unsupported override)
  are counted separately per investigation.
"""
import argparse
import json
import re
from pathlib import Path
from statistics import mean, pstdev

import pandas as pd
from sklearn.metrics import f1_score

from main.validate import validate

ROOT = Path(__file__).resolve().parent.parent
CLASSES = ["benign", "dos", "probe", "bruteforce"]


def agent_label(row):
    a = row["assessment"] or {}
    if row["status"] != "complete" or not a:
        return "no_answer"
    d = a.get("decision")
    if d == "benign":
        return "benign"
    if d == "attack":
        return a.get("suspected_class") if a.get("suspected_class") in CLASSES else "attack-unspecified"
    return "abstain"


def evidence_stats(trace_file):
    v = validate(trace_file)
    events = [json.loads(l) for l in Path(trace_file).read_text(encoding="utf-8").splitlines() if l.strip()]
    a = next((e.get("assessment") for e in events if e["event"] == "assessment"), None) or {}
    shown = {i for e in events if e["event"] == "tool_call" for i in e.get("evidence_ids", [])}  # same registry as validate
    refs = [i.strip().strip("[]") for f in a.get("key_findings", []) for i in f.get("evidence_ids", [])]
    bad_findings = {int(m.group(1)) for p in v["problems"] for m in [re.match(r"finding (\d+)", p)] if m}
    level = [p for p in v["problems"] if not p.startswith("finding ")]
    return {"refs": len(refs), "refs_resolved": sum(r in shown for r in refs),
            "findings": len(a.get("key_findings", [])), "unsupported_findings": len(bad_findings),
            "assessment_problems": level, "tools_complete": not any("required tools" in p for p in v["problems"])}


def summarise(rows, truth):
    y_true = [truth[r["record_id"]] for r in rows]
    y_pred = [r["agent"] for r in rows]
    benign = [r for r in rows if truth[r["record_id"]] == "benign"]
    decided = [r for r in rows if r["agent"] in CLASSES]
    ev = [r["ev"] for r in rows]
    s = {
        "cases": len(rows),
        "accuracy_strict": mean(p == t for p, t in zip(y_pred, y_true)),
        "macro_f1_strict": f1_score(y_true, y_pred, labels=CLASSES, average="macro", zero_division=0),
        "false_positive_rate": sum(r["agent"] not in ("benign", "abstain", "no_answer") for r in benign) / len(benign),
        "abstention_rate": mean(r["agent"] == "abstain" for r in rows),
        "incomplete_rate": mean(r["agent"] == "no_answer" for r in rows),
        "coverage": len(decided) / len(rows),
        "accuracy_on_decided": mean(r["agent"] == truth[r["record_id"]] for r in decided) if decided else None,
        "required_tools_complete_rate": mean(e["tools_complete"] for e in ev),
        "evidence_refs_resolved": sum(e["refs_resolved"] for e in ev) / max(1, sum(e["refs"] for e in ev)),
        "unsupported_claim_rate": sum(e["unsupported_findings"] for e in ev) / max(1, sum(e["findings"] for e in ev)),
        "investigations_with_assessment_problems": mean(bool(e["assessment_problems"]) for e in ev),
        "certainty_counts": pd.Series([(r["assessment"] or {}).get("certainty") for r in rows]).value_counts().to_dict(),
        "detector_accuracy_same_cases": mean(r["predicted"] == truth[r["record_id"]] for r in rows),
    }
    for k in ["latency_seconds", "prompt_tokens", "output_tokens", "llm_calls", "tool_calls", "peak_ollama_rss_mb"]:
        vals = [r[k] for r in rows]
        s[k] = {"mean": mean(vals), "sd": pstdev(vals), "min": min(vals), "max": max(vals)}
    j = [r["energy_kwh"] * 3.6e6 for r in rows]
    s["energy_joules"] = {"mean": mean(j), "sd": pstdev(j), "total": sum(j)}
    s["energy_method"] = sorted({r["energy_method"] for r in rows})
    # agent vs detector
    fix = sum(r["predicted"] != truth[r["record_id"]] and r["agent"] == truth[r["record_id"]] for r in rows)
    brk = sum(r["predicted"] == truth[r["record_id"]] and r["agent"] != truth[r["record_id"]] for r in rows)
    s["agent_vs_detector"] = {"agent_fixes_detector_error": fix, "agent_breaks_correct_detector": brk,
                              "agrees_with_detector": sum(r["agent"] == r["predicted"] for r in rows)}
    return s


def main(repeat):
    cases = pd.read_csv(ROOT / "eval" / "test_cases.csv")
    truth = dict(zip(cases.record_id, cases.true_class))
    group = dict(zip(cases.record_id, cases.group))
    detector = dict(zip(cases.record_id, cases.predicted))
    out, table = {}, []
    for config in ["baseline", "efficient"]:
        f = ROOT / "results" / f"eval_{config}.jsonl"
        if not f.exists():
            continue
        rows = [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
        rows = [r for r in rows if r["repeat"] == repeat]
        for r in rows:
            r["agent"], r["predicted"], r["ev"] = agent_label(r), detector[r["record_id"]], evidence_stats(r["trace_file"])
            table.append({"config": config, "record_id": r["record_id"], "group": group[r["record_id"]],
                          "true": truth[r["record_id"]], "detector": r["predicted"], "agent": r["agent"],
                          "certainty": (r["assessment"] or {}).get("certainty"), "latency_s": r["latency_seconds"],
                          "energy_j": round(r["energy_kwh"] * 3.6e6), "unsupported_findings": r["ev"]["unsupported_findings"],
                          "findings": r["ev"]["findings"], "assessment_problems": "; ".join(r["ev"]["assessment_problems"])})
        out[config] = summarise(rows, truth)
    t = pd.DataFrame(table)
    t.to_csv(ROOT / "results" / "eval_cases_table.csv", index=False)
    t["correct"] = t.agent == t.true
    t["detector_correct"] = t.detector == t.true
    out["per_group"] = (t.groupby(["group", "config"])[["correct", "detector_correct"]].sum().astype(int)
                        .reset_index().to_dict("records"))
    (ROOT / "results" / "eval_metrics.json").write_text(json.dumps(out, indent=2, default=float), encoding="utf-8")
    for c in ["baseline", "efficient"]:
        if c in out:
            s = out[c]
            print(f"\n== {c} ({s['cases']} cases)")
            for k in ["accuracy_strict", "macro_f1_strict", "false_positive_rate", "abstention_rate", "incomplete_rate",
                      "coverage", "accuracy_on_decided", "detector_accuracy_same_cases", "required_tools_complete_rate",
                      "evidence_refs_resolved", "unsupported_claim_rate", "investigations_with_assessment_problems"]:
                print(f"  {k:42s} {s[k]:.3f}" if isinstance(s[k], float) else f"  {k:42s} {s[k]}")
            print("  certainty", s["certainty_counts"], "| agent vs detector", s["agent_vs_detector"])
            print(f"  latency {s['latency_seconds']['mean']:.1f} s (sd {s['latency_seconds']['sd']:.1f}), energy "
                  f"{s['energy_joules']['mean']:.0f} J (sd {s['energy_joules']['sd']:.0f}), tokens in "
                  f"{s['prompt_tokens']['mean']:.0f} out {s['output_tokens']['mean']:.0f}, peak "
                  f"{s['peak_ollama_rss_mb']['mean']:.0f} MB (max {s['peak_ollama_rss_mb']['max']})")
    print("\n", t.pivot_table(index="group", columns="config", values="correct", aggfunc="sum")
          .join(t[t.config == "baseline"].groupby("group").detector_correct.sum()).to_string())


def repeat_agreement():
    """Do identical runs (temperature 0, seed 42) give the same decisions? Also how much do time and energy vary?"""
    for config in ["baseline", "efficient"]:
        f = ROOT / "results" / f"eval_{config}.jsonl"
        if not f.exists():
            continue
        rows = [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
        by = {}
        for r in rows:
            by.setdefault(r["record_id"], {})[r["repeat"]] = r
        pairs = [(v[1], v[2]) for v in by.values() if 1 in v and 2 in v]
        if not pairs:
            continue
        same = sum(agent_label(a) == agent_label(b) for a, b in pairs)
        same_text = sum(a["assessment"] == b["assessment"] for a, b in pairs)
        dt = [b["latency_seconds"] - a["latency_seconds"] for a, b in pairs]
        de = [(b["energy_kwh"] - a["energy_kwh"]) * 3.6e6 for a, b in pairs]
        print(f"{config}: {len(pairs)} paired cases; same label {same}, identical assessment JSON {same_text}; "
              f"latency diff mean {mean(dt):+.1f} s (sd {pstdev(dt):.1f}); energy diff mean {mean(de):+.0f} J (sd {pstdev(de):.0f})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=1)
    main(ap.parse_args().repeat)
    repeat_agreement()
