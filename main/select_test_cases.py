"""Choose the fixed set of held-out TEST cases for the agent evaluation (run once; the output is the frozen case list).

Usage: python -m main.select_test_cases
Uses the saved detector predictions and the eval-only labels to form the groups below, then samples each group
with a fixed seed. The agent never sees this file or the labels. Records used during development are excluded.
"""
import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
USED_IN_DEVELOPMENT = {"R000000", "R043483", "R022978"}
ap = argparse.ArgumentParser()
ap.add_argument("--seed", type=int, default=42)
ap.add_argument("--out", default="eval/test_cases.csv")
ap.add_argument("--exclude", nargs="*", default=[], help="earlier case lists whose records must not be reused")
args = ap.parse_args()
SEED, OUT = args.seed, ROOT / args.out
for f in args.exclude:
    USED_IN_DEVELOPMENT |= set(pd.read_csv(ROOT / f)["record_id"])
if OUT.exists():
    raise SystemExit(f"{OUT} already exists; a case list is chosen once and never redrawn")

pred = pd.read_csv(ROOT / "results" / "test_predictions.csv")
lab = pd.read_csv(ROOT / "eval" / "test_labels_EVAL_ONLY.csv")[["record_id", "true_class", "true_type"]]
d = pred.merge(lab, on="record_id")
d = d[~d.record_id.isin(USED_IN_DEVELOPMENT)]
d["top"] = d[[c for c in d.columns if c.startswith("score_")]].max(axis=1)
right, wrong = d.predicted == d.true_class, d.predicted != d.true_class

groups = []  # (group name, rows, how many)
for c, n in [("benign", 5), ("dos", 3), ("probe", 3), ("bruteforce", 3)]:
    groups.append((f"clear {c}", d[right & (d.true_class == c) & (d.top >= 0.99)], n))
groups += [
    ("missed attack (attack predicted benign)", d[(d.true_class != "benign") & (d.predicted == "benign")], 3),
    ("false alarm (benign predicted attack)", d[(d.true_class == "benign") & (d.predicted != "benign")], 2),
    ("wrong attack class", d[wrong & (d.true_class != "benign") & (d.predicted != "benign")], 3),
]
for c in ["benign", "dos", "probe", "bruteforce"]:
    groups.append((f"uncertain {c} (correct, top score < 0.7)", d[right & (d.true_class == c) & (d.top < 0.7)], 1))

picked = []
for name, rows, n in groups:
    take = rows.sample(min(n, len(rows)), random_state=SEED)
    picked.append(take.assign(group=name, group_size=len(rows)))
    print(f"{name:45s} available {len(rows):6d}  taken {len(take)}")
cases = pd.concat(picked)
# spread the order so a stopped run still covers several groups
cases = cases.sample(frac=1, random_state=SEED)[["record_id", "group", "group_size", "true_class", "true_type", "predicted", "top"]]
OUT.write_text(cases.to_csv(index=False), encoding="utf-8")
print(len(cases), "cases ->", OUT)
print(cases.true_class.value_counts().to_dict())
