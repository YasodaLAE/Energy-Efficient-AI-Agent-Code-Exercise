"""Investigation tools. Each tool returns a plain dict that can be saved as JSON."""
import hashlib
from pathlib import Path

import joblib
import pandas as pd

import numpy as np
import shap 
import json
import re
from rank_bm25 import BM25Okapi

ROOT = Path(__file__).resolve().parent.parent
CAT_COLS = ["proto", "service", "conn_state", "history"]

_model = joblib.load(ROOT / "models" / "lgbm.joblib")
_encoder = joblib.load(ROOT / "models" / "encoder.joblib")
# test flows (R000000...) and validation flows for development (R100000...); the agent only sees record IDs
_flows = pd.concat([pd.read_csv(ROOT / "results" / f) for f in ["test_flows.csv", "val_flows.csv"]
                    if (ROOT / "results" / f).exists()]).set_index("record_id")
_explainer = shap.TreeExplainer(_model)
MODEL_ID = "lgbm-" + hashlib.sha256((ROOT / "models" / "lgbm.joblib").read_bytes()).hexdigest()[:12]
_ref_num = pd.read_csv(ROOT / "results" / "benign_reference_numeric.csv", index_col="feature")
_ref_cat = pd.read_csv(ROOT / "results" / "benign_reference_categorical.csv", dtype={"value": str})
_share = {(f, v): s for f, v, s in _ref_cat[["feature", "value", "benign_share"]].itertuples(index=False)}
_passages = [json.loads(l) for l in (ROOT / "knowledge" / "passages.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]

REFERENCE = "benign training flows (n=29,257), median/quartiles and value shares"

def _clean_id(record_id) -> str:
    return str(record_id).strip().upper()

def _encode(record_id: str) -> pd.DataFrame:
    X = _flows.loc[[record_id]].copy()
    X[CAT_COLS] = _encoder.transform(X[CAT_COLS])
    return X

def _sig(x: float) -> float:
    return float(f"{x:.6g}")

def run_detector(record_id: str) -> dict:
    record_id = _clean_id(record_id)
    if record_id not in _flows.index:
        return {"status": "error", "error": f"unknown record_id '{record_id}'"}
    # X = _flows.loc[[record_id]].copy()
    # X[CAT_COLS] = _encoder.transform(X[CAT_COLS])
    X = _encode(record_id)
    scores = _model.predict_proba(X)[0]
    classes = list(_model.classes_)
    return {
        "status": "ok",
        "record_id": record_id,
        "model_id": MODEL_ID,
        "predicted_class": classes[scores.argmax()],
        "class_scores": {c: _sig(float(s)) for c, s in zip(classes, scores)},
    }

def inspect_traffic(record_id: str) -> dict:
    record_id = _clean_id(record_id)
    if record_id not in _flows.index:
        return {"status": "error", "error": f"unknown record_id '{record_id}'"}
    row = _flows.loc[record_id]

    numeric = {}
    for f, r in _ref_num.iterrows():
        v = float(row[f])
        iqr = r["q75"] - r["q25"]
        if iqr == 0:
            if v == r["median"]:
                pos = f"same as benign typical value ({r['median']:g})"
            else:
                pos = f"differs from benign typical value {r['median']:g}; only {r['share_nonzero']:.1%} of benign flows are non-zero"        
        elif v > r["q75"] + 1.5 * iqr:
            pos = "far above benign range"
        elif v < r["q25"] - 1.5 * iqr:
            pos = "far below benign range"
        elif r["q25"] <= v <= r["q75"]:
            pos = "within benign middle 50%"
        else:
            pos = "outside benign middle 50%, not extreme"
        numeric[f] = {"value": v, "benign_median": r["median"], "benign_q25": r["q25"],
                      "benign_q75": r["q75"], "benign_share_nonzero": round(r["share_nonzero"], 4),
                      "position": pos}

    categorical = {}
    for f in _ref_cat["feature"].unique():
        v = str(row[f])
        categorical[f] = {"value": v, "benign_share": _share.get((f, v), 0.0)}

    return {"status": "ok", "record_id": record_id, "reference": REFERENCE,
            "numeric": numeric, "categorical": categorical}

def explain_prediction(record_id: str, target_class: str = "", top_k: int = 5) -> dict:
    record_id = _clean_id(record_id)
    try:
        top_k = max(1, min(10, int(top_k)))
    except (TypeError, ValueError):
        return {"status": "error", "error": "top_k must be a whole number between 1 and 10"}
    if record_id not in _flows.index:
        return {"status": "error", "error": f"unknown record_id '{record_id}'"}
    classes = list(_model.classes_)
    raw = _flows.loc[[record_id]]
    X = _encode(record_id)
    if not target_class:
        target_class = classes[_model.predict_proba(X)[0].argmax()]
    if target_class not in classes:
        return {"status": "error", "error": f"target_class must be one of {classes}"}
    k = classes.index(target_class)

    sv = np.asarray(_explainer.shap_values(X))
    vals = sv[0, :, k] if sv.shape[-1] == len(classes) else sv[k, 0, :]
    base = float(np.ravel(_explainer.expected_value)[k])
    margin = float(_model.predict(X, raw_score=True)[0][k])
    contribs = sorted(
        [{"feature": f, "value": str(raw.iloc[0][f]), "contribution": round(float(c), 4)}
         for f, c in zip(X.columns, vals)],
        key=lambda d: abs(d["contribution"]), reverse=True)

    return {"status": "ok", "record_id": record_id, "model_id": MODEL_ID,
            "explained_class": target_class,
            "output_scale": "LightGBM raw margin (softmax logit) for the explained class; probabilities come from a softmax over all four class margins",
            "base_value": round(base, 4),
            "sum_of_contributions": round(float(vals.sum()), 4),
            "supporting": [d for d in contribs if d["contribution"] > 0][:top_k], "model_margin": round(margin, 4),
            "opposing": [d for d in contribs if d["contribution"] < 0][:top_k]}

def _tok(s):
    return re.findall(r"[a-z0-9]+", str(s).lower())

_bm25 = BM25Okapi([_tok(p["source_title"] + " " + p["text"]) for p in _passages])

def retrieve_knowledge(query, k=3):
    try:
        k = max(1, min(int(k), 5))
    except (TypeError, ValueError):
        return {"status": "error", "error": "k must be a whole number from 1 to 5"}
    terms = _tok(query)
    if not terms:
        return {"status": "error", "error": "query is empty"}
    scores = _bm25.get_scores(terms)
    best = sorted(range(len(scores)), key=lambda i: -scores[i])[:k]
    hits = [{"passage_id": _passages[i]["passage_id"], "source_title": _passages[i]["source_title"],
             "url": _passages[i]["url"], "version": _passages[i]["version"], "score": _sig(scores[i]), "text": _passages[i]["text"]}
            for i in best if scores[i] > 0]
    if not hits:
        return {"status": "no_match", "query": str(query), "passages": []}
    return {"status": "ok", "query": str(query), "passages": hits}
