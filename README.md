# Evidence-based network intrusion investigation with a small local LLM agent

A local agent investigates single network flows from the NetsLab-5GORAN-IDD dataset. It calls four tools
(intrusion detector, traffic inspection, SHAP explanation, knowledge retrieval), logs every call to a JSONL
trace, and returns a structured assessment whose evidence IDs are checked by a validator. A baseline
(Qwen3-4B-Instruct-2507) and an efficient configuration (Qwen3-1.7B) are compared. Everything runs locally on a
CPU laptop through Ollama.

## Start here

| What | Where |
|---|---|
| Sample investigation (incident report, JSON assessment, trace) | `submission_sample/` |
| Results per test case | `results/eval_cases_table.csv` |
| Summary metrics | `results/eval_metrics.json` |
| Raw resource and energy logs, both configs (per case: latency, tokens, calls, peak memory, energy) | `results/eval_baseline.jsonl`, `results/eval_efficient.jsonl` |
| Prompts, generation settings, budgets, model digests | `results/config_freeze.json` |
| Code | `main/` |
| Commands | below |

## Repository

| Path | Contents |
|---|---|
| `01_explore.ipynb` | data exploration, cleaning, split, detector training and test evaluation |
| `00_llm_tool_test.ipynb` | early tool-calling test of candidate models |
| `main/` | data preparation, detector training, agent tools and harness, validator, evaluation scripts |
| `models/` | deployed detector `lgbm.joblib` (model ID `lgbm-1bd127382e1f`) and `encoder.joblib` |
| `knowledge/` | knowledge collection (`passages.jsonl`, 54 passages) |
| `results/` | predictions, benign reference, frozen configuration, evaluation and diagnostic results, audit |
| `eval/` | development and test case lists; label files used only by the evaluation scripts |
| `traces/` | JSONL execution trace of every investigation |
| `start_eval.bat` | runs the full test evaluation on Windows; safe to restart, finished cases are skipped |

## Setup

Windows 11, Intel Core i5-1135G7 (4 cores, no GPU), 7.7 GB RAM, Python 3.12.2, Ollama 0.40.22.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
ollama pull qwen3:4b-instruct-2507-q4_K_M
ollama pull qwen3:1.7b
```

| Config | Model | Size | Licence |
|---|---|---|---|
| baseline | [`qwen3:4b-instruct-2507-q4_K_M`](https://ollama.com/library/qwen3:4b-instruct-2507-q4_K_M) (digest `0edcdef34593...`); weights: [Qwen/Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) | 4.0B, Q4_K_M, 2.5 GB | Apache-2.0 |
| efficient | [`qwen3:1.7b`](https://ollama.com/library/qwen3:1.7b) (digest `8f68893c685c...`); weights: [Qwen/Qwen3-1.7B](https://huggingface.co/Qwen/Qwen3-1.7B) | 1.7B, Q4_K_M, 1.4 GB | Apache-2.0 |

Prompts, generation settings, budgets and full digests: `results/config_freeze.json`.

Data: Kaggle `netslabdemo/netslab-5g-oran-idd`, version 4 (CC BY 4.0). Put `Network_Dataset.csv` in the
repository root; its SHA-256 is checked (`656FF0FE4A5B2A4234A6916D2A24E57BA96A1302FB01F5EA3D32AEA3090420F9`).

## Commands

```
python -m main.prepare_data                  # rebuild the split from the raw CSV
python -m main.train_detector                # retrain the detector, log time and energy
python -m main.build_knowledge               # rebuild the knowledge collection

python -m main.run_case R018657 --model qwen3:1.7b --prompt v4     # one investigation + incident report
python -m main.run_case --rerun submission_sample/trace.jsonl      # rerun an investigation from its trace
python -m main.validate submission_sample/trace.jsonl              # validate a trace

python -m main.run_eval --config baseline    # test evaluation (also: --config efficient, --repeat 2)
python -m main.eval_metrics                  # metrics
python -m main.run_diagnostic --config baseline    # diagnostic: knowledge tool unavailable
python -m main.diagnostic_metrics
```

## Measurement

Energy: CodeCarbon 3.3.3, whole machine; CPU measured (Windows energy interface), RAM modelled. The model is
loaded once before timing. Peak memory: Ollama processes, sampled every 0.5 s. Detector setup is logged separately
in `results/train_record.json`; idle machine power in `results/idle_power.jsonl`.

## Knowledge sources

MITRE ATT&CK technique descriptions (mitre/cti), Zeek connection-log documentation (v9.0.2), Nmap Reference Guide
(OS detection), RFC 1035 and RFC 2818. Each passage records its source URL and version.
