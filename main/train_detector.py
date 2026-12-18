"""Train the detector from the raw CSV (reproduces the notebook), and run the detector ablations.

Usage:
  python -m main.train_detector            retrain LightGBM into models/retrain/ (the frozen models/ stay untouched),
                                           measure training time and energy, check it reproduces the saved model
  python -m main.train_detector --ablations   extra models on the VALIDATION split, one row each in
                                              results/detector_ablations.csv (finished rows are skipped)

Pipeline (same as 01_explore.ipynb and main.prepare_data): 4 classes -> victim-IP label cleaning -> dedup ->
stratified 70/15/15 split (seed 42) -> OrdinalEncoder fit on TRAIN (min_frequency 50, unknown -> -1) ->
LightGBM, 100 trees, class_weight balanced, random_state 42. Training energy is reported separately from the
agent investigations (CodeCarbon, same measured/modelled label as main.run_eval).
"""
import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
from codecarbon import OfflineEmissionsTracker
from lightgbm import LGBMClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import f1_score, recall_score
from sklearn.preprocessing import OrdinalEncoder

from main.prepare_data import CAT_COLS, build_split
from main.run_eval import energy_method

ROOT = Path(__file__).resolve().parent.parent
RETRAIN = ROOT / "models" / "retrain"
ABLATIONS = ROOT / "results" / "detector_ablations.csv"


def encode(train, others, cols):
    enc = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1, min_frequency=50)
    enc.fit(train[cols])
    out = []
    for d in [train, *others]:
        d = d.copy()
        d[cols] = enc.transform(d[cols])
        out.append(d)
    return enc, out


def measured(fn):
    """Run fn() inside a CodeCarbon tracker; return (result, seconds, joules, method)."""
    t = OfflineEmissionsTracker(country_iso_code="IRL", measure_power_secs=1, save_to_file=False,
                                log_level="error", tracking_mode="machine")
    t.start()
    t0 = time.perf_counter()
    result = fn()
    seconds = time.perf_counter() - t0
    t.stop()
    return result, round(seconds, 2), round(t.final_emissions_data.energy_consumed * 3.6e6, 1), energy_method(t)


def lgbm(class_weight="balanced"):
    return LGBMClassifier(n_estimators=100, class_weight=class_weight, random_state=42, verbose=-1)


def retrain():
    (train, val, test, features), prep_seconds, prep_joules, _ = measured(build_split)  # load + clean + dedup + split
    (enc, (tr, te)), enc_seconds, enc_joules, _ = measured(lambda: encode(train, [test], CAT_COLS))
    model, seconds, joules, method = measured(lambda: lgbm().fit(tr[features], train["attack_category"]))
    RETRAIN.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, RETRAIN / "lgbm.joblib")
    joblib.dump(enc, RETRAIN / "encoder.joblib")

    saved = pd.read_csv(ROOT / "results" / "test_predictions.csv")
    pred = model.predict(te[features])
    proba = model.predict_proba(te[features])
    same_labels = bool((pred == saved["predicted"].values).all())
    max_score_diff = float(abs(proba - saved[[f"score_{c}" for c in model.classes_]].values).max())
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()[:12]
    rec = {"trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rows_train": len(train),
           "train_seconds": seconds, "train_energy_joules": joules,
           "data_preparation_seconds": prep_seconds, "data_preparation_energy_joules": prep_joules,
           "encoding_seconds": enc_seconds, "encoding_energy_joules": enc_joules,
           "energy_note": "machine-wide, sampled every 1 s: coarse for steps of a few seconds",
           "energy_method": method,
           "model_file_kb": round((RETRAIN / "lgbm.joblib").stat().st_size / 1024, 1),
           "test_predictions_identical_to_saved": same_labels, "max_class_score_difference": max_score_diff,
           "test_macro_f1": f1_score(test["attack_category"], pred, average="macro"),
           "sha256_retrained": sha(RETRAIN / "lgbm.joblib"), "sha256_frozen": sha(ROOT / "models" / "lgbm.joblib")}
    (ROOT / "results" / "train_record.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    print(json.dumps(rec, indent=2))


def ablations():
    train, val, test, features = build_split()
    done = set(pd.read_csv(ABLATIONS)["name"]) if ABLATIONS.exists() else set()
    y_tr, y_va = train["attack_category"], val["attack_category"]
    runs = [  # (name, feature list, model factory)
        ("lgbm reference (as deployed)", features, lambda: lgbm()),
        ("lgbm without class_weight", features, lambda: lgbm(None)),
        ("lgbm with src_port", features + ["src_port"], lambda: lgbm()),
        ("lgbm without dst_port", [f for f in features if f != "dst_port"], lambda: lgbm()),
        *[(f"random forest {n} trees", features,
           (lambda n=n: RandomForestClassifier(n_estimators=n, class_weight="balanced", random_state=42, n_jobs=-1)))
          for n in (25, 50, 100)],
    ]
    for name, feats, make in runs:
        if name in done:
            print("skip (done):", name)
            continue
        _, (tr, va) = encode(train, [val], CAT_COLS)
        model, seconds, joules, method = measured(lambda: make().fit(tr[feats], y_tr))
        pred = model.predict(va[feats])
        path = ROOT / "results" / "_ablation_model.joblib"
        joblib.dump(model, path)
        size_kb = round(path.stat().st_size / 1024, 1)
        path.unlink()
        row = {"name": name, "split": "validation", "macro_f1": round(f1_score(y_va, pred, average="macro"), 4),
               **{f"f1_{c}": round(v, 4) for c, v in zip(sorted(y_va.unique()),
                                                         f1_score(y_va, pred, average=None, labels=sorted(y_va.unique())))},
               "benign_fpr": round(float(((y_va == "benign") & (pred != "benign")).sum() / (y_va == "benign").sum()), 5),
               "bruteforce_recall": round(recall_score(y_va, pred, labels=["bruteforce"], average="macro"), 4),
               "train_seconds": seconds, "train_energy_joules": joules, "model_file_kb": size_kb, "energy_method": method}
        pd.DataFrame([row]).to_csv(ABLATIONS, mode="a", header=not ABLATIONS.exists(), index=False)
        print(row, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ablations", action="store_true")
    a = ap.parse_args()
    ablations() if a.ablations else retrain()
