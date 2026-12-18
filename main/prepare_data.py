"""Rebuild the train / validation / test split from the raw CSV, exactly as in 01_explore.ipynb.

Usage:  python -m main.prepare_data

Steps (same order and seeds as the notebook):
  4 classes -> victim-IP label cleaning -> one row per uid -> one row per (19 features + class)
  -> stratified 70/15/15 split by attack_type (random_state 42).
Checks that the rebuilt test part equals the saved results/test_flows.csv, then writes the
validation flows for development (agent-facing features only) and their labels (eval/ only).
Validation record IDs start at R100000 so they look like any other record to the agent.
"""
import hashlib
import io
from pathlib import Path

import joblib
import pandas as pd
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "Network_Dataset.csv"
RAW_SHA256 = "656ff0fe4a5b2a4234a6916d2a24e57ba96a1302fb01f5ea3d32aea3090420f9"
CLASSES = ["benign", "dos", "probe", "bruteforce"]
VICTIM = "192.168.0.10"
LABELS = ["attack_category", "attack_type", "traffic_type"]
IDS = ["uid", "src_ip", "dst_ip", "src_port"]
CAT_COLS = ["proto", "service", "conn_state", "history"]
VAL_ID_START = 100000


def build_split():
    sha = hashlib.sha256(RAW.read_bytes()).hexdigest()
    if sha != RAW_SHA256:
        raise SystemExit(f"Network_Dataset.csv has SHA-256 {sha}, expected {RAW_SHA256} (Kaggle version 4)")
    df = pd.read_csv(RAW, low_memory=False)
    d = df[df["attack_category"].isin(CLASSES)]
    clean = d[(d["attack_category"] == "benign") | (d["dst_ip"] == VICTIM)]
    features = [c for c in clean.columns if c not in LABELS + IDS]
    dedup = clean.drop_duplicates(subset="uid").drop_duplicates(subset=features + ["attack_category"])
    train, temp = train_test_split(dedup, test_size=0.30, stratify=dedup["attack_type"], random_state=42)
    val, test = train_test_split(temp, test_size=0.50, stratify=temp["attack_type"], random_state=42)
    return train, val, test, features


def main():
    train, val, test, features = build_split()
    print("rows: train", len(train), "| val", len(val), "| test", len(test))

    saved = pd.read_csv(ROOT / "results" / "test_flows.csv")
    rebuilt = test[features].reset_index(drop=True)
    rebuilt.insert(0, "record_id", [f"R{i:06d}" for i in range(len(test))])
    rebuilt = pd.read_csv(io.StringIO(rebuilt.to_csv(index=False)))  # same dtypes as the saved file
    same = rebuilt.equals(saved)
    print("rebuilt test part equals saved results/test_flows.csv:", same)
    if not same:
        raise SystemExit("split is not reproduced; nothing written")

    vid = [f"R{VAL_ID_START + i:06d}" for i in range(len(val))]
    flows = val[features].reset_index(drop=True)
    flows.insert(0, "record_id", vid)
    flows.to_csv(ROOT / "results" / "val_flows.csv", index=False)

    model = joblib.load(ROOT / "models" / "lgbm.joblib")
    enc = joblib.load(ROOT / "models" / "encoder.joblib")
    X = val[features].copy()
    X[CAT_COLS] = enc.transform(X[CAT_COLS])
    scores = pd.DataFrame(model.predict_proba(X), columns=[f"score_{c}" for c in model.classes_])
    scores.insert(0, "predicted", model.predict(X))
    scores.insert(0, "record_id", vid)
    scores.to_csv(ROOT / "results" / "val_predictions.csv", index=False)

    pd.DataFrame({"record_id": vid, "uid": val["uid"].values, "true_class": val["attack_category"].values,
                  "true_type": val["attack_type"].values}).to_csv(ROOT / "eval" / "val_labels_EVAL_ONLY.csv", index=False)
    print("wrote results/val_flows.csv, results/val_predictions.csv, eval/val_labels_EVAL_ONLY.csv")


if __name__ == "__main__":
    main()
