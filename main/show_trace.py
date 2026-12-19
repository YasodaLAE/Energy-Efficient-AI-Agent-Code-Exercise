"""Print a trace step by step: the model's turns, each tool call with its call ID, arguments and the evidence
lines shown to the model, then the final assessment.

Usage: python -m main.show_trace traces/<investigation_id>.jsonl   (or: --latest)
"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("trace", nargs="?")
    ap.add_argument("--latest", action="store_true", help="show the most recent trace in traces/")
    args = ap.parse_args()
    path = max((ROOT / "traces").glob("*.jsonl"), key=lambda p: p.stat().st_mtime) if args.latest else Path(args.trace)

    for line in path.read_text(encoding="utf-8").splitlines():
        e = json.loads(line)
        if e["event"] == "start":
            print(f"INVESTIGATION {e['investigation_id']}\n  record {e['record_id']} | model {e['model']} | "
                  f"prompt {e.get('prompt_version')} | budgets {e['budgets']}\n")
        elif e["event"] == "llm_call":
            print(f"[{e['ts'][11:19]}] model turn {e['turn']} ({e['purpose']}): {e['seconds']:.1f} s, "
                  f"{e['prompt_tokens']} tokens in / {e['output_tokens']} out")
        elif e["event"] == "tool_call":
            print(f"\n[{e['ts'][11:19]}] {e['call_id']} {e['tool']}({json.dumps(e['args'])}) -> {e['status']}, "
                  f"{e['seconds']:.2f} s")
            for row in str(e.get("shown_to_model", "")).splitlines():
                print("    " + row)
            print()
        elif e["event"] == "assessment":
            print("\nFINAL ASSESSMENT")
            print(json.dumps(e.get("assessment"), indent=2, ensure_ascii=False))
        elif e["event"] == "end":
            print(f"\nstatus: {e['status']} | all required tools used: {e['complete']}")


if __name__ == "__main__":
    main()
