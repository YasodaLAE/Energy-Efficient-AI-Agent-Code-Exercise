"""Record the exact configuration used for the final evaluation (run once, before touching the test cases).

Usage: python -m main.freeze_config
Writes results/config_freeze.json (run 1 used the earlier copy results/config_freeze_run1.json; v4 behaviour
was verified identical when v5 was added): file hashes, prompt texts, generation options, budgets and Ollama model digests.
run_eval checks the hashes again before every case, so a changed file cannot silently mix into the results.
"""
import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

from main import harness as h

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "config_freeze.json"
EVAL_PROMPTS = ["v4", "v5", "v6"]  # v4 = frozen run 1; v5 = findings-first schema (fresh cases)
CONFIGS = {"baseline": "qwen3:4b-instruct-2507-q4_K_M", "efficient": "qwen3:1.7b"}
FILES = ["main/harness.py", "main/tools.py", "main/validate.py", "knowledge/passages.jsonl",
         "models/lgbm.joblib", "models/encoder.joblib", "results/benign_reference_numeric.csv",
         "results/benign_reference_categorical.csv", "results/test_flows.csv", "results/val_flows.csv"]


def sha(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def current():
    """Everything that must stay identical between the baseline and efficient runs."""
    digests = {m.model: m.digest for m in h.ollama.list().models}
    return {
        "prompt_version": h.PROMPT_VERSION,
        "system_prompt": h.PROMPTS[h.PROMPT_VERSION]["system"],
        "final_prompt": h.PROMPTS[h.PROMPT_VERSION]["final"],
        "prompts": {v: {"system": h.PROMPTS[v]["system"], "final": h.PROMPTS[v]["final"],
                        "assessment_schema": h.PROMPTS[v].get("schema") or h.ASSESSMENT_SCHEMA}
                    for v in EVAL_PROMPTS},
        "options": h.OPTIONS, "final_options": h.FINAL_OPTIONS,
        "budgets": {"max_tool_calls": h.MAX_TOOL_CALLS, "max_llm_turns": h.MAX_LLM_TURNS,
                    "max_total_tokens": h.MAX_TOTAL_TOKENS, "max_seconds": h.MAX_SECONDS},
        "required_tools": h.REQUIRED_TOOLS,
        "configs": {name: {"model": m, "ollama_digest": digests.get(m), "think": False} for name, m in CONFIGS.items()},
        "file_sha256": {f: sha(f) for f in FILES},
    }


if __name__ == "__main__":
    cfg = current()
    cfg.update({"frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "ollama_version": h.ollama.Client()._client.get("/api/version").json().get("version"),
                "machine": {"platform": platform.platform(), "processor": platform.processor(),
                            "python": platform.python_version()}})
    OUT.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print("frozen:", OUT)
    print(json.dumps({k: cfg[k] for k in ("prompt_version", "configs", "ollama_version")}, indent=2))
