# Evidence-based network intrusion investigation with a small local LLM agent

A local agent investigates single network flows from the NetsLab-5GORAN-IDD dataset. For each case it calls four
tools (intrusion detector, traffic inspection against a benign reference, SHAP explanation, retrieval from a
small security knowledge collection), writes every call to a JSONL trace, and returns a structured assessment
whose evidence IDs are checked by a validator. Two configurations are compared on the same cases: a baseline
(Qwen3-4B-Instruct-2507) and an efficient configuration (Qwen3-1.7B).

Everything runs locally on a CPU laptop through Ollama. No proprietary model is part of the system.

## Repository map

| Path | Contents |
|---|---|
| `01_explore.ipynb` | Part 1: data exploration, cleaning decisions, split, detector training and test evaluation |
| `00_llm_tool_test.ipynb` | early tool-calling test of candidate models |
| `main/prepare_data.py` | rebuilds the cleaned, deduplicated 70/15/15 split from the raw CSV and checks it matches the saved test split |
| `main/train_detector.py` | retrains the LightGBM detector (into `models/retrain/`), measures time and energy, checks it reproduces the deployed model; `--ablations` runs detector ablations on the validation split |
| `main/tools.py` | the four agent tools |
| `main/build_knowledge.py` | builds `knowledge/passages.jsonl` (MITRE ATT&CK, Zeek, plus `knowledge/extra_passages.jsonl`) |
| `main/harness.py` | agent loop: tool schemas, argument checks, one tool per turn, reminders, budgets, trace writing, structured final assessment |
| `main/validate.py` | trace validator (required tools, evidence IDs resolve, numbers match cited evidence, consistency checks) |
| `main/run_case.py` | run or rerun one investigation and render a readable incident report |
| `main/freeze_config.py`, `main/run_eval.py` | freeze the evaluated configuration; resumable evaluation with latency, tokens, peak memory and energy per case |
| `main/run_diagnostic.py` | diagnostic run with the knowledge tool failing |
| `main/eval_metrics.py`, `main/diagnostic_metrics.py` | evaluation and diagnostic metrics |
| `main/audit_view.py` | manual audit helper (claims next to the evidence they cite) |
| `main/compare_models.py`, `main/select_test_cases.py`, `main/v5_gate.py`, `main/idle_power.py`, `main/resources.py` | model comparison on development cases, test-case selection, pre-registered prompt decision, idle power, peak-memory sampling |
| `models/` | deployed detector `lgbm.joblib` (model ID `lgbm-1bd127382e1f`) and `encoder.joblib` |
| `knowledge/` | knowledge collection (`passages.jsonl`) and hand-curated extra passages |
| `results/` | saved predictions, benign reference statistics, frozen configuration, evaluation logs and metrics |
| `eval/` | development and test case lists and the evaluation-only label files (never read by any tool) |
| `traces/` | JSONL execution traces of every investigation |
| `submission_sample/` | one complete sample: `incident_report.md`, `final_assessment.json`, `trace.jsonl` |
| `report/` | LaTeX report source |
| `start_eval.bat`, `start_tonight.bat` | one-click unattended runs on Windows (resume after a restart) |

## Setup

Tested on Windows 11, Intel Core i5-1135G7 (4 cores, no GPU), 7.7 GB RAM, Python 3.12.2, Ollama 0.40.22.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Install Ollama (https://ollama.com) and pull the two models:

```
ollama pull qwen3:4b-instruct-2507-q4_K_M
ollama pull qwen3:1.7b
```

| Config | Ollama tag | Digest | Parameters / quantisation | Licence |
|---|---|---|---|---|
| baseline | `qwen3:4b-instruct-2507-q4_K_M` | `0edcdef34593...` | 4.0B, Q4_K_M | Apache-2.0 ([Qwen/Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507)) |
| efficient | `qwen3:1.7b` | `8f68893c685c...` | 1.7B (Ollama reports 2.0B including embeddings), Q4_K_M | Apache-2.0 ([Qwen/Qwen3-1.7B](https://huggingface.co/Qwen/Qwen3-1.7B)) |

Full digests, prompts, generation settings and budgets are in `results/config_freeze.json`.

## Data

Dataset: NetsLab-5GORAN-IDD, Kaggle `netslabdemo/netslab-5g-oran-idd`, version 4, licence CC BY 4.0.
Only `Network_Dataset.csv` (Zeek flow records, 227,184,406 bytes) is used. Download it into the repository root;
`prepare_data` checks its SHA-256 (`656FF0FE4A5B2A4234A6916D2A24E57BA96A1302FB01F5EA3D32AEA3090420F9`).

## Commands

Run from the repository root with the virtual environment active.

```
# 1. data split (reproduces the notebook; writes validation files, checks the test split)
python -m main.prepare_data

# 2. detector training (writes models/retrain/, compares with the deployed model, logs time and energy)
python -m main.train_detector
python -m main.train_detector --ablations

# 3. knowledge collection (downloads MITRE ATT&CK data and Zeek source at pinned versions)
python -m main.build_knowledge

# 4. one investigation, its validation and a readable incident report (reports/)
python -m main.run_case R018657 --model qwen3:1.7b --prompt v4
python -m main.run_case --rerun submission_sample/trace.jsonl
python -m main.validate submission_sample/trace.jsonl

# 5. evaluation on the fixed test cases (resumable; refuses to run if the frozen configuration changed)
python -m main.run_eval --config baseline
python -m main.run_eval --config efficient
python -m main.run_eval --config baseline --repeat 2
python -m main.run_eval --config efficient --repeat 2
python -m main.eval_metrics

# 6. diagnostic run: knowledge tool unavailable
python -m main.run_diagnostic --config baseline
python -m main.run_diagnostic --config efficient
python -m main.diagnostic_metrics

# 7. background power reference
python -m main.idle_power
```

On Windows, `start_eval.bat` runs step 5 (first repeat) unattended and can be started again after a restart.

## Measurement notes

Energy is measured with CodeCarbon 3.3.3 in machine mode: CPU energy is read from the Windows Energy Meter
Interface (measured), RAM energy is modelled. Readings cover the whole machine, so background processes are
included; `results/idle_power.jsonl` gives the idle level for context. Each evaluation run loads the model once
untimed (warm-up) before the timed cases. Peak memory is the resident memory of the Ollama processes (including
the `llama-server` runner) and the Python process, sampled every 0.5 s.

## Knowledge sources

MITRE ATT&CK technique descriptions (mitre/cti, `enterprise-attack.json`, data modified 2026-07-31) for T1498,
T1498.001, T1499, T1499.001, T1499.002, T1046, T1595, T1595.001, T1110, T1110.001; Zeek connection-log
documentation (zeek/zeek v9.0.2, `scripts/base/protocols/conn/main.zeek`); Nmap Reference Guide, OS Detection
(CC BY); RFC 1035 section 4.2 and RFC 2818 section 2.3. Each passage records its source URL and version.
