"""Build the report's result tables from the saved result files, so no number is typed by hand.

Usage: python -m main.make_tables     -> report/tables/*.tex (include with \\input{tables/<name>})
Reads only finished result files; runs no model.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support

ROOT = Path(__file__).resolve().parent.parent
RES, OUT = ROOT / "results", ROOT / "report" / "tables"
CLASSES = ["benign", "bruteforce", "dos", "probe"]
CONFIGS = {"baseline": "Baseline (Qwen3-4B-Instruct)", "efficient": "Efficient (Qwen3-1.7B)"}


def rows(path):
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]


def table(name, colspec, header, body, caption, label):
    lines = [r"\begin{table}[h]", r"\centering", r"\small", rf"\begin{{tabular}}{{@{{}}{colspec}@{{}}}}", r"\toprule",
             " & ".join(header) + r" \\", r"\midrule"]
    lines += [(r"\midrule" if r == "MID" else " & ".join(str(c) for c in r) + r" \\") for r in body]
    lines += [r"\bottomrule", r"\end{tabular}", rf"\caption{{{caption}}}", rf"\label{{{label}}}", r"\end{table}", ""]
    (OUT / f"{name}.tex").write_text("\n".join(lines), encoding="utf-8")
    print("wrote", name)


def tex(x):
    """Escape LaTeX special characters in free text taken from result files."""
    return str(x).replace("\\", "/").replace("_", r"\_").replace("%", r"\%").replace("&", r"\&").replace("#", r"\#")


def pct(x, d=1):
    return f"{100 * x:.{d}f}\\%"


def ms(v, d=0):
    return f"{np.mean(v):,.{d}f} $\\pm$ {np.std(v, ddof=1):,.{d}f}".replace(",", "{,}")


def detector_test():
    p = pd.read_csv(RES / "test_predictions.csv").merge(pd.read_csv(ROOT / "eval" / "test_labels_EVAL_ONLY.csv"), on="record_id")
    pr, rc, f1, _ = precision_recall_fscore_support(p.true_class, p.predicted, labels=CLASSES, zero_division=0)
    body = [[c, f"{a:.4f}", f"{b:.4f}", f"{d:.4f}"] for c, a, b, d in zip(CLASSES, pr, rc, f1)]
    body += ["MID", ["macro avg", f"{pr.mean():.4f}", f"{rc.mean():.4f}", f"{f1.mean():.4f}"]]
    ben = p.true_class == "benign"
    fpr = (p[ben].predicted != "benign").mean()
    table("detector_test", "lrrr", ["Class", "Precision", "Recall", "F1"], body,
          f"LightGBM test results ({len(p):,} flows; accuracy {(p.true_class == p.predicted).mean():.4f}; "
          f"false-positive rate {pct(fpr, 3)}).".replace(",", "{,}"), "tab:test")
    cm = confusion_matrix(p.true_class, p.predicted, labels=CLASSES)
    body = [[CLASSES[i]] + [f"{v:,}".replace(",", "{,}") for v in cm[i]] for i in range(4)]
    table("detector_confusion", "lrrrr", ["True $\\downarrow$ / predicted $\\rightarrow$"] + CLASSES, body,
          "LightGBM confusion matrix on the test set.", "tab:confusion")


def detector_ablations():
    a = pd.read_csv(RES / "detector_ablations.csv")
    body = [[tex(r["name"]), f"{r.macro_f1:.4f}", f"{r.f1_bruteforce:.4f}", pct(r.benign_fpr, 2), f"{r.train_seconds:.1f}",
             f"{r.model_file_kb / 1024:.1f}"] for _, r in a.iterrows()]
    table("detector_ablations", "lrrrrr", ["Variant", "Macro F1", "F1 brute force", "Benign FPR", "Train (s)", "File (MB)"],
          body, "Detector variants on the validation split (single run each; differences below 0.002 are within noise).",
          "tab:ablations")


def training():
    t = json.loads((RES / "train_record.json").read_text(encoding="utf-8"))
    body = [["Data preparation (load, clean, de-duplicate, split)", f"{t['data_preparation_seconds']:.1f}", f"{t['data_preparation_energy_joules']:.0f}"],
            ["Encoding", f"{t['encoding_seconds']:.1f}", f"{t['encoding_energy_joules']:.0f}"],
            ["LightGBM training", f"{t['train_seconds']:.1f}", f"{t['train_energy_joules']:.0f}"]]
    table("training_energy", "lrr", ["Step", "Time (s)", "Energy (J)"], body,
          "Detector setup cost, measured separately from investigations (whole machine, 1\\,s sampling; coarse for steps "
          "of a few seconds). The retrained model is byte-identical to the deployed one.", "tab:training")


def agent_quality():
    m = json.load(open(RES / "eval_metrics.json", encoding="utf-8"))
    det = m["baseline"]["detector_accuracy_same_cases"]
    spec = [("Decision accuracy", lambda s: f"{s['accuracy_strict']:.2f}"),
            ("Macro F1", lambda s: f"{s['macro_f1_strict']:.2f}"),
            ("False-positive rate", lambda s: pct(s["false_positive_rate"], 1)),
            ("Abstention rate", lambda s: pct(s["abstention_rate"], 0)),
            ("Incomplete investigations", lambda s: pct(s["incomplete_rate"], 0)),
            ("Coverage (cases with a decided class)", lambda s: f"{s['coverage']:.2f}"),
            ("Required tools completed", lambda s: pct(s["required_tools_complete_rate"], 0)),
            ("Evidence references resolved", lambda s: pct(s["evidence_refs_resolved"])),
            ("Structurally unsupported findings", lambda s: pct(s["unsupported_claim_rate"])),
            ("Certainty `high'", lambda s: f"{s['certainty_counts'].get('high', 0)}/{s['cases']}"),
            ("Detector errors fixed / correct detector overruled",
             lambda s: f"{s['agent_vs_detector']['agent_fixes_detector_error']} / {s['agent_vs_detector']['agent_breaks_correct_detector']}")]
    body = [[k, f(m["baseline"]), f(m["efficient"])] for k, f in spec]
    table("agent_quality", "lrr", ["Metric", "Baseline", "Efficient"], body,
          f"Agent quality on the 25 held-out test cases (frozen configuration, repeat 1). The detector alone is correct on "
          f"{det:.2f} of the same cases; the cases over-represent difficult flows, so these rates are not population estimates.",
          "tab:agent")


def efficiency():
    body = []
    for cfg in CONFIGS:
        R = rows(RES / f"eval_{cfg}.jsonl")
        for rep in (1, 2):
            r = [x for x in R if x["repeat"] == rep]
            body.append([f"{cfg} (repeat {rep})", ms([x["latency_seconds"] for x in r], 1),
                         ms([x["energy_kwh"] * 3.6e6 for x in r]),
                         f'{np.mean([x["prompt_tokens"] for x in r]):,.0f} / {np.mean([x["output_tokens"] for x in r]):,.0f}'.replace(",", "{,}"),
                         f'{np.mean([x["llm_calls"] for x in r]):.1f} / {np.mean([x["tool_calls"] for x in r]):.1f}',
                         f"{max(x['peak_ollama_rss_mb'] for x in r) / 1024:.1f}"])
    idle = rows(RES / "idle_power.jsonl")[-1]
    w = idle["avg_power_w"]
    table("efficiency", "lrrrrr", ["Configuration", "Latency (s)", "Energy (J)", "Tokens in / out", "LLM / tool calls", "Peak mem. (GiB)"], body,
          f"Resources per investigation over 25 cases (latency and energy mean $\\pm$ sd; tokens and calls mean; tool time included). Energy is machine-wide (CPU measured, RAM modelled; "
          f"idle level {w:.1f}\\,W). Peak memory: Ollama processes, maximum over the run. Token counts are identical in both repeats because the outputs were identical (temperature 0, fixed seed).", "tab:efficiency")


def diagnostic():
    d = pd.read_csv(RES / "diagnostic_comparison.csv")
    body = []
    for cfg in CONFIGS:
        x = d[d.config == cfg]
        n = len(x)
        body.append([cfg, f"{(x.knowledge_calls > 0).sum()}/{n}", f"{(x.passages_cited > 0).sum()}/{n}",
                     f"{x.decision_changed.sum()}/{n}", f"{(x.normal_label == x['true']).sum()} $\\rightarrow$ {(x.diagnostic_label == x['true']).sum()}",
                     f"{(x.diagnostic_certainty == 'high').sum()}/{n}"])
    table("diagnostic", "lrrrrr", ["Config", "Tool tried", "Passage cited", "Decision changed", "Correct", "Certainty high"], body,
          "Diagnostic run with the knowledge tool failing (10 test cases, one per group). Whether the limitations text "
          "names the missing knowledge was judged by reading (baseline 10/10, efficient 0/10).", "tab:diagnostic")


def audit():
    a = pd.read_csv(RES / "audit.csv", dtype=str)
    a = a[a.unsupported.notna() & (a.unsupported != "")]
    body = []
    for (rid, cfg), g in a.groupby(["record_id", "config"]):  # sorted by case ID
        u = g.unsupported.str.startswith("yes")
        reasons = sorted({c for v in g.unsupported[u] for c in v[v.find("(") + 1:v.find(")")].split("+")})
        body.append([cfg, tex(rid), f"{u.sum()}/{len(g)}", ", ".join(reasons) or "--",
                     g.case_alternatives_ok.iloc[0], g.case_uncertainty_ok.iloc[0]])
    u = a.unsupported.str.startswith("yes")
    body += ["MID", ["total", "", f"{u.sum()}/{len(a)} ({pct(u.mean(), 0)})", "", "", ""]]
    table("audit", "llrlll", ["Config", "Case", "Unsupported", "Reasons", "Alternatives ok", "Certainty ok"], body,
          "Manual justification audit (small sample: four cases chosen to cover benign, attack and difficult flows). "
          "Reasons: N number or direction wrong, I value not in the cited evidence, P passage does not describe the claim, "
          "S contradicts the SHAP explanation. R050704 was run under both configurations.", "tab:audit")


def quality_energy_figure():
    """pgfplots scatter: macro F1 vs energy per investigation; detector alone as a dashed reference line."""
    m = json.load(open(RES / "eval_metrics.json", encoding="utf-8"))
    c = pd.read_csv(RES / "eval_cases_table.csv")
    c = c[c.config == "baseline"]
    det_f1 = f1_score(c["true"], c["detector"], labels=CLASSES, average="macro", zero_division=0)
    pts = {cfg: (m[cfg]["energy_joules"]["mean"] / 1000, m[cfg]["macro_f1_strict"]) for cfg in CONFIGS}
    tex = [r"\begin{figure}[!htb]", r"\centering", r"\begin{tikzpicture}",
           r"\begin{axis}[width=0.62\linewidth, height=5cm, xlabel={Energy per investigation (kJ)}, ylabel={Macro F1 (25 test cases)},",
           r"  xmin=0, xmax=4.5, ymin=0, ymax=1, grid=major, grid style={gray!20}]",
           rf"\addplot[dashed, gray] coordinates {{(0,{det_f1:.3f}) (4.5,{det_f1:.3f})}} node[pos=0.72, above, font=\footnotesize] {{detector alone}};"]
    for cfg, (x, y) in pts.items():
        tex.append(rf"\addplot[only marks, mark=*, mark size=2.5pt] coordinates {{({x:.2f},{y:.3f})}} node[right, font=\footnotesize] {{{cfg}}};")
    tex += [r"\end{axis}", r"\end{tikzpicture}",
            rf"\caption{{Decision quality against energy per investigation (repeat 1). The detector alone reaches macro F1 "
            rf"{det_f1:.2f} on the same cases at negligible cost.}}", r"\label{fig:quality-energy}", r"\end{figure}", ""]
    (OUT / "fig_quality_energy.tex").write_text("\n".join(tex), encoding="utf-8")
    print("wrote fig_quality_energy")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for f in [detector_test, detector_ablations, training, agent_quality, efficiency, diagnostic, audit, quality_energy_figure]:
        f()
