"""Check one investigation trace: are all cited evidence IDs real, and is the final assessment consistent?

Usage:  python -m main.validate traces/INV-....jsonl   (several files allowed)
"""
import json
import re
import sys
from pathlib import Path

REQUIRED_TOOLS = ["run_detector", "inspect_traffic", "explain_prediction", "retrieve_knowledge"]
CLASSES = ["benign", "dos", "probe", "bruteforce"]
ID_AT_START = re.compile(r"^\[([^\]]+)\]")
NUMBER = re.compile(r"(?<![\w.#])[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?(?![\w#])", re.IGNORECASE)


CLASS_WORDS = {  # words a finding would use when it describes each attack class
    "dos": ("flood", "denial", "dos", "exhaust", "overwhelm", "volume"),
    "probe": ("scan", "probe", "probing", "reconnaissance", "fingerprint", "discovery"),
    "bruteforce": ("brute", "password", "login", "credential", "guess", "authentication"),
}


def numbers(text):
    """Numbers written in a text, ignoring the ID in brackets at the start of an evidence line."""
    return [float(x) for x in NUMBER.findall(ID_AT_START.sub("", text))]


def close(x, y):
    return abs(x - y) <= 0.01 * max(abs(x), abs(y)) or abs(x - y) < 1e-9


def read_trace(path):
    """Read the JSONL trace; a damaged line (e.g. cut off by a reboot) is reported, not fatal."""
    events, damaged = [], []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            damaged.append(n)
    return events, damaged


def validate(path):
    events, damaged = read_trace(path)
    problems, notes = [], []
    if damaged:
        problems.append(f"damaged trace lines: {damaged}")
    kinds = [e["event"] for e in events]
    if "start" not in kinds:
        problems.append("no start event")
    end = next((e for e in events if e["event"] == "end"), None)
    if end is None:
        problems.append("no end event (run was interrupted)")

    tool_calls = [e for e in events if e["event"] == "tool_call"]
    shown = {i for e in tool_calls for i in e.get("evidence_ids", [])}
    # the exact line the model saw for each evidence ID, to check numbers quoted in claims
    line_of = {}
    for e in tool_calls:
        for line in (e.get("shown_to_model") or "").splitlines():
            m = ID_AT_START.match(line)
            if m:
                line_of[m.group(1)] = line
    ok_tools = {e["tool"] for e in tool_calls if e["status"] in ("ok", "no_match")}
    missing = [t for t in REQUIRED_TOOLS if t not in ok_tools]
    if missing:
        problems.append(f"required tools without a successful call: {missing}")
    detector = next((e["result"] for e in tool_calls if e["tool"] == "run_detector" and e["status"] == "ok"), None)

    a_event = next((e for e in events if e["event"] == "assessment"), None)
    a = a_event.get("assessment") if a_event else None
    if a_event is None:
        problems.append("no final assessment")
    elif not a_event.get("valid_json"):
        problems.append("final assessment is not valid JSON")
    else:
        findings = a.get("key_findings", [])
        if not findings:
            problems.append("assessment has no key findings")
        for k, f in enumerate(findings, 1):
            ids = [i.strip().strip("[]") for i in f.get("evidence_ids", [])]   # accept "[C2.duration]" too
            unknown = [i for i in ids if i not in shown]
            if not ids:
                problems.append(f"finding {k} cites no evidence")
            if unknown:
                problems.append(f"finding {k} cites IDs that were never shown in this run: {unknown}")
            if ids and all("#" in i for i in ids):
                problems.append(f"finding {k} cites only knowledge passages, no observed evidence")
            claim = f.get("claim", "")
            # numbers in the claim must appear (within 1%) in the lines of the evidence it cites
            cited_numbers = [x for i in ids for x in numbers(line_of.get(i, ""))]
            for x in numbers(claim):
                if not any(close(x, y) for y in cited_numbers):
                    problems.append(f"finding {k}: number {x:g} is not in the evidence it cites")
            # a claim about what the detector said must name the detector's actual class
            if detector and ("C1" in ids or "detector" in claim.lower()):
                named = [c for c in CLASSES if re.search(rf"\b{c}\b", claim, re.IGNORECASE)]
                if named and detector["predicted_class"] not in named:
                    problems.append(f"finding {k} misstates the detector: it predicted "
                                    f"{detector['predicted_class']}, the claim names {named}")
        d, cls, sev, cert = a.get("decision"), a.get("suspected_class"), a.get("severity"), a.get("certainty")
        if d == "insufficient_evidence" and cert == "high":
            problems.append("insufficient_evidence with high certainty")
        if d == "attack" and (cls == "none" or sev == "none"):
            problems.append("decision attack but suspected_class or severity is none")
        if d == "benign" and (cls != "none" or sev in ("medium", "high")):
            problems.append("decision benign but an attack class or medium/high severity is given")
        # the suspected class must be described by at least one finding (keyword check, documented in the report)
        if d == "attack" and cls in CLASS_WORDS:
            text = " ".join(f.get("claim", "") for f in findings).lower()
            if not any(w in text for w in CLASS_WORDS[cls]):
                problems.append(f"suspected class {cls} is not described by any finding")
        top = max(detector["class_scores"].values()) if detector else None
        if cert == "high" and top is not None and top < 0.7:
            notes.append(f"certainty high although the detector's top score is only {top:.2f}")
        if detector and d in ("attack", "benign"):
            agent_label = "benign" if d == "benign" else cls
            if agent_label != detector["predicted_class"]:
                notes.append(f"agent ({agent_label}) disagrees with detector ({detector['predicted_class']})")
                # overriding the detector needs observed evidence (inspect_traffic / explanation), not only passages
                observed = [i for f in findings for i in (x.strip().strip("[]") for x in f.get("evidence_ids", []))
                            if i in shown and "#" not in i and i.split(".")[0] != "C1"]
                if not observed:
                    problems.append("unsupported override: the agent disagrees with the detector "
                                    "but cites no observed traffic or explanation evidence")

    return {"trace": str(path), "investigation_id": events[0]["investigation_id"] if events else None,
            "status": end["status"] if end else "interrupted", "valid": not problems,
            "problems": problems, "notes": notes, "shown_evidence_ids": len(shown)}


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(json.dumps(validate(p), indent=2))
