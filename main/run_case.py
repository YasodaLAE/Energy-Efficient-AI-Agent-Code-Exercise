"""Run or rerun one investigation, validate its trace and write a readable incident report.

Usage:
  python -m main.run_case R100000 --model qwen3:1.7b --prompt v3
  python -m main.run_case --rerun traces/INV-R100000-qwen3_1.7b-....jsonl   (same record, model and prompt)
"""
import argparse
import json
from pathlib import Path

from main import harness as h
from main.validate import read_trace, validate

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"


def incident_report(trace_path, check):
    """Readable report rendered from the trace's JSON assessment (the JSON stays the source of truth)."""
    events, _ = read_trace(trace_path)
    start = events[0]
    end = next((e for e in events if e["event"] == "end"), {})
    a = next((e.get("assessment") for e in events if e["event"] == "assessment"), None) or {}
    det = next((e["result"] for e in events if e["event"] == "tool_call" and e["tool"] == "run_detector"
                and e["status"] == "ok"), {})
    lines = [f"# Incident report {start['investigation_id']}", "",
             f"- Record: {start['record_id']}  |  model: {start['model']}  |  prompt: {start.get('prompt_version')}",
             f"- Investigation status: {end.get('status', 'interrupted')}  |  validator: "
             f"{'passed' if check['valid'] else 'FAILED'}",
             f"- Detector ({det.get('model_id', '-')}): {det.get('predicted_class', '-')} "
             f"(scores {det.get('class_scores', {})})", "",
             "## Assessment",
             f"- Decision: **{a.get('decision', '-')}**  |  suspected class: {a.get('suspected_class', '-')}  |  "
             f"severity: {a.get('severity', '-')}  |  certainty (agent): {a.get('certainty', '-')}", "",
             "## Key findings"]
    for f in a.get("key_findings", []):
        lines.append(f"- {f.get('claim', '')}  [{', '.join(f.get('evidence_ids', []))}]")
    lines += ["", f"**Alternatives:** {a.get('alternatives', '-')}", "",
              f"**Limitations:** {a.get('limitations', '-')}", "",
              f"**Recommended response:** {a.get('recommended_response', '-')}", "",
              "## Validator", *(f"- {p}" for p in check["problems"] or ["no problems found"]),
              *(f"- note: {n}" for n in check["notes"]), "",
              f"Trace: `{Path(trace_path).name}`"]
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"{start['investigation_id']}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def short(path):
    """Path relative to the project folder, for printing."""
    p = Path(path).resolve()
    root = Path(__file__).resolve().parent.parent
    return str(p.relative_to(root)) if p.is_relative_to(root) else str(p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("record_id", nargs="?")
    ap.add_argument("--model", default=h.MODEL)
    ap.add_argument("--prompt", default=h.PROMPT_VERSION)
    ap.add_argument("--rerun", help="trace file of an earlier run to repeat with the same settings")
    args = ap.parse_args()

    if args.rerun:
        start = read_trace(args.rerun)[0][0]
        rid, model, prompt, think = start["record_id"], start["model"], start.get("prompt_version", "v1"), start.get("think")
    else:
        if not args.record_id:
            ap.error("give a record_id or --rerun <trace>")
        rid, model, prompt = args.record_id, args.model, args.prompt
        think = False if model.startswith("qwen3") else None

    out = h.investigate(rid, model=model, think=think, prompt_version=prompt)
    check = validate(out["trace_file"])
    report = incident_report(out["trace_file"], check)
    print(json.dumps({"investigation_id": out["investigation_id"], "status": out["status"],
                      "assessment": out["assessment"], "validator": check["problems"], "notes": check["notes"],
                      "trace": short(out["trace_file"]), "report": short(report)}, indent=2))
    if args.rerun:
        old = next((e.get("assessment") for e in read_trace(args.rerun)[0] if e["event"] == "assessment"), None) or {}
        new = out["assessment"] or {}
        print("same decision as the original run:",
              (old.get("decision"), old.get("suspected_class")) == (new.get("decision"), new.get("suspected_class")))


if __name__ == "__main__":
    main()
