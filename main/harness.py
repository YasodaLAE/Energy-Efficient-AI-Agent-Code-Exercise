"""Agent harness: runs the local model, calls tools, enforces budgets, writes the trace."""
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from main import tools
import json 
import ollama

def _schema(name, description, properties, required):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required}}}

RID = {"record_id": {"type": "string", "description": "ID of the flow record under investigation, e.g. R000123"}}

SCHEMAS = [
    _schema("run_detector",
            "Run the trained intrusion detector on the flow. Returns the predicted class "
            "(benign, dos, probe or bruteforce) and a score for each class. Required in every investigation.",
            RID, ["record_id"]),
    _schema("inspect_traffic",
            "Show the flow's behaviour (duration, packets, bytes, port, service, connection state, history) "
            "and how each value compares with normal benign traffic.",
            RID, ["record_id"]),
    _schema("explain_prediction",
            "Explain the detector's decision with SHAP: which features pushed the score towards or away from a class.",
            {**RID,
             "target_class": {"type": "string", "enum": ["benign", "dos", "probe", "bruteforce"],
                              "description": "Class to explain. Leave out to explain the predicted class."},
             "top_k": {"type": "integer", "description": "How many features to list (1-10, default 5)."}},
            ["record_id"]),
    _schema("retrieve_knowledge",
            "Search a local library of security references (MITRE ATT&CK techniques, Zeek connection codes, "
            "Nmap). Returns passages with IDs to cite. Passages describe attacks in general; "
            "they do not prove that this flow is an attack.",
            {"query": {"type": "string", "description": "Short search words taken from the observed traffic values"},
             "k": {"type": "integer", "description": "Number of passages (1-5, default 3)."}},
            ["query"]),
]

FUNCS = {"run_detector": tools.run_detector, "inspect_traffic": tools.inspect_traffic,
         "explain_prediction": tools.explain_prediction, "retrieve_knowledge": tools.retrieve_knowledge}

TOOLS = {s["function"]["name"]: {"fn": FUNCS[s["function"]["name"]],
                                 "required": set(s["function"]["parameters"]["required"]),
                                 "allowed": set(s["function"]["parameters"]["properties"])}
         for s in SCHEMAS}

def dispatch(name, args):
    t0 = time.perf_counter()
    spec = TOOLS.get(name)
    if spec is None:
        result = {"status": "error", "error": f"unknown tool '{name}'. Available tools: {', '.join(TOOLS)}"}
    elif not isinstance(args, dict):
        result = {"status": "error", "error": "arguments must be a JSON object"}
    elif set(args) - spec["allowed"] or spec["required"] - set(args):
        result = {"status": "error", "error": f"wrong arguments {sorted(args)} for {name}; "
                  f"required: {sorted(spec['required'])}, allowed: {sorted(spec['allowed'])}"}
    else:
        try:
            result = spec["fn"](**args)
        except Exception as e:
            result = {"status": "error", "error": f"tool failed: {type(e).__name__}: {e}"}
    return result, round(time.perf_counter() - t0, 4)

MODEL = "qwen2.5:1.5b"
PROMPT_VERSION = "v4"     # default; v1-v3 kept so earlier development runs stay reproducible
OPTIONS = {"temperature": 0, "seed": 42, "num_ctx": 8192, "num_predict": 512}
FINAL_OPTIONS = {**OPTIONS, "num_predict": 1200}   # the final JSON form is longer; 512 cut some forms off
SUCCESS = ("ok", "no_match")   # a tool call counts as done if the tool worked, even when the search found nothing
MAX_TOOL_CALLS = 8        # executed tool calls (4 required + room for retries / one extra check)
MAX_LLM_TURNS = 12        # model calls in the tool loop, including turns whose requests were all skipped
MAX_TOTAL_TOKENS = 40000  # prompt + output tokens summed over all model calls
MAX_SECONDS = 900         # wall-clock limit for one investigation

_STEPS = ("You are a network security analyst investigating one network flow record. "
          "Investigate in this order: 1) run_detector; 2) inspect_traffic; 3) explain_prediction; "
          "4) retrieve_knowledge with a query made of the protocol, connection state and behaviour you actually observed in inspect_traffic. "
          "Call one tool at a time and read its result before choosing the next call. ")
_PASSAGES = ("Retrieved passages describe attacks in general and do not prove that this flow is an attack; "
             "link each passage ID you cite to a specific observed value. ")
_EXTRA = ("If, after the four tools, the results conflict with each other, you may make one extra tool call to check the conflict; "
          "say in one sentence why. When you are finished, stop calling tools and reply only with the word DONE.")
_CITE = ("Each claim must be one short sentence about an observed value and must cite the IDs shown in square brackets "
         "in the tool results it comes from (without the brackets). ")

PROMPTS = {
    # v1: used until 2026-12-13 ~17:40
    "v1": {"system": _STEPS + "The detector score alone is not proof: base your conclusion on the observed traffic values and the explanation. "
                     + _PASSAGES + "When all four tools have been used, stop calling tools and reply only with the word DONE.",
           "final": ("Now give your final assessment as JSON. " + _CITE.replace("(without the brackets). ",
                     "(without the brackets), plus any passage IDs that support it. ")
                     + "certainty is your own confidence in the decision, not the detector score. "
                     "Choose insufficient_evidence if the tool results disagree or do not support a clear decision."),
           "shap_scale_line": False, "extra_call": False},
    # v2: student decision 2026-12-13 ~17:40 (insufficient_evidence "not a safe default", SHAP scale, one extra call)
    "v2": {"system": _STEPS + "The detector score alone is not proof: base your conclusion on the observed traffic values and the explanation. "
                     + _PASSAGES + _EXTRA,
           "final": ("Now give your final assessment as JSON. "
                     "Choose attack or benign when the observed traffic values, the explanation and the detector point the same way. "
                     "Choose insufficient_evidence only when they genuinely conflict or required evidence is missing; it is not a safe default. "
                     "suspected_class must be the class that your own findings describe. " + _CITE
                     + "Cite a passage ID only if that passage describes the observed behaviour. "
                     "certainty is your own confidence in the decision, not the detector score: use high only when all the evidence agrees. "
                     "In alternatives, name the most likely other explanation."),
           "shap_scale_line": True, "extra_call": True},
    # v3: neutral wording after v2 overrode a confident benign detector result without evidence (student OK ~18:30)
    "v3": {"system": _STEPS + "Base your conclusion on all the evidence together: the detector, the observed traffic values and the explanation. "
                     + _PASSAGES + _EXTRA,
           "final": ("Now give your final assessment as JSON. "
                     "Decide attack or benign when the tool results agree; choose insufficient_evidence when they conflict or required evidence is missing. "
                     "If your decision differs from the detector's prediction, a key finding must cite the specific evidence that contradicts it. "
                     "suspected_class must be the class that your own findings describe, or none for benign. " + _CITE
                     + "Cite a passage ID only if that passage describes the observed behaviour. "
                     "certainty is your own confidence in the decision, not the detector score: use high only when all the evidence agrees. "
                     "In alternatives, name the most likely other explanation."),
           "shap_scale_line": True, "extra_call": True},
}
# v4: v1 behaved best on the dev cases; adds the SHAP class/scale line (brief requirement). The extra call is left out:
# it was never used in any v2/v3 run. Passages wording updated because the library now also holds normal-protocol text.
PROMPTS["v4"] = {**PROMPTS["v1"], "shap_scale_line": True,
                 "system": PROMPTS["v1"]["system"].replace(_PASSAGES,
                     "Retrieved passages describe attacks or normal protocol behaviour in general and do not prove what this flow is; "
                     "link each passage ID you cite to a specific observed value. ")}
SYSTEM = PROMPTS[PROMPT_VERSION]["system"]
FINAL = PROMPTS[PROMPT_VERSION]["final"]
REQUIRED_TOOLS = ["run_detector", "inspect_traffic", "explain_prediction", "retrieve_knowledge", ]
ASSESSMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["attack", "benign", "insufficient_evidence"]},
        "suspected_class": {"type": "string", "enum": ["dos", "probe", "bruteforce", "none"]},
        "severity": {"type": "string", "enum": ["none", "low", "medium", "high"]},
        "certainty": {"type": "string", "enum": ["low", "medium", "high"]},
        "key_findings": {"type": "array", "maxItems": 4, "items": {"type": "object",
            "properties": {"claim": {"type": "string", "maxLength": 200},
                           "evidence_ids": {"type": "array", "items": {"type": "string"}}},
            "required": ["claim", "evidence_ids"]}},
        "alternatives": {"type": "string", "maxLength": 300},
        "limitations": {"type": "string", "maxLength": 300},
        "recommended_response": {"type": "string", "maxLength": 300},
    },
    "required": ["decision", "suspected_class", "severity", "certainty", "key_findings",
                 "alternatives", "limitations", "recommended_response"],
}
# v5: the same fields, but the model writes its findings and alternatives BEFORE it chooses the decision
# (JSON is generated in field order), and each finding cites at most 4 IDs (an unbounded list once ran away).
_V5_ORDER = ["key_findings", "alternatives", "decision", "suspected_class", "severity", "certainty",
             "limitations", "recommended_response"]
ASSESSMENT_SCHEMA_V5 = {
    "type": "object",
    "properties": {k: ASSESSMENT_SCHEMA["properties"][k] for k in _V5_ORDER},
    "required": _V5_ORDER,
}
ASSESSMENT_SCHEMA_V5["properties"]["key_findings"] = {
    **ASSESSMENT_SCHEMA["properties"]["key_findings"],
    "items": {**ASSESSMENT_SCHEMA["properties"]["key_findings"]["items"],
              "properties": {"claim": {"type": "string", "maxLength": 200},
                             "evidence_ids": {"type": "array", "maxItems": 4, "items": {"type": "string"}}}}}
PROMPTS["v5"] = {**PROMPTS["v4"], "schema": ASSESSMENT_SCHEMA_V5,
                 "final": PROMPTS["v4"]["final"] + " Write the key findings and alternatives first; then choose "
                          "the decision and suspected class that follow from those findings."}
# v6 (post-hoc): v4 + alternatives must give at least one plausible benign explanation (no examples given,
# small models copy them). Same field order as v4.
ASSESSMENT_SCHEMA_V6 = {**ASSESSMENT_SCHEMA, "properties": {**ASSESSMENT_SCHEMA["properties"],
                        "alternatives": {"type": "string", "minLength": 20, "maxLength": 300}}}
PROMPTS["v6"] = {**PROMPTS["v4"], "schema": ASSESSMENT_SCHEMA_V6,
                 "final": PROMPTS["v4"]["final"] + " In alternatives, give at least one plausible benign explanation "
                          "for the observed values, even if you decide attack."}
TRACE_DIR = Path(__file__).resolve().parent.parent / "traces"
ID_LINE = re.compile(r"^\[([^\]]+)\]", re.MULTILINE)   # evidence IDs that brief() shows at the start of a line


class Trace:
    """Append-only JSONL trace: one line per event, forced to disk at once, so a crash or reboot keeps everything so far."""

    def __init__(self, record_id, model):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.investigation_id = f"INV-{record_id}-{model.replace(':', '_')}-{stamp}"
        TRACE_DIR.mkdir(exist_ok=True)
        self.path = TRACE_DIR / f"{self.investigation_id}.jsonl"

    def log(self, event, **fields):
        line = {"investigation_id": self.investigation_id, "event": event,
                "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), **fields}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, default=str) + "\n")
            f.flush()
            os.fsync(f.fileno())


def _chat(model, messages, llm_log, trace, purpose, think=None, options=None, **kwargs):
    """One LLM call; logs its time, token counts and the start of what the model wrote."""
    if think is not None:
        kwargs["think"] = think
    t0 = time.perf_counter()
    r = ollama.chat(model=model, messages=messages, options=options or OPTIONS, **kwargs)
    entry = {"turn": len(llm_log) + 1, "purpose": purpose, "seconds": round(time.perf_counter() - t0, 2),
             "prompt_tokens": r.prompt_eval_count, "output_tokens": r.eval_count,
             "load_seconds": round((r.load_duration or 0) / 1e9, 2),
             "tool_requests": [tc.function.name for tc in (r.message.tool_calls or [])],
             "content_start": (r.message.content or "")[:300],
             "thinking_start": (getattr(r.message, "thinking", None) or "")[:300]}
    llm_log.append(entry)
    trace.log("llm_call", **entry)
    return r


def final_assessment(model, messages, llm_log, trace, think=None, final=FINAL, schema=None):
    r = _chat(model, messages + [{"role": "user", "content": final}], llm_log, trace, "final_assessment",
              think, options=FINAL_OPTIONS, format=schema or ASSESSMENT_SCHEMA)
    try:
        assessment = json.loads(r.message.content)
        trace.log("assessment", valid_json=True, assessment=assessment)
        return assessment, True
    except json.JSONDecodeError:
        trace.log("assessment", valid_json=False, raw=r.message.content)
        return {"error": "assessment was not valid JSON", "raw": r.message.content}, False


def brief(name, cid, r, shap_scale_line=True):
    if r.get("status") != "ok":
        return f"[{cid}] {r.get('status')}: {r.get('error', 'no result')}"
    if name == "run_detector":
        s = ", ".join(f"{c} {v:g}" for c, v in r["class_scores"].items())
        return f"[{cid}] detector {r['model_id']} predicts {r['predicted_class']} (class scores: {s})"
    if name == "inspect_traffic":
        lines = [f"[{cid}] values of this flow compared with benign training traffic"]
        typical = []
        for f, d in r["numeric"].items():
            if d["position"].startswith(("within", "same")):
                typical.append(f)
            else:
                lines.append(f"[{cid}.{f}] {d['value']:g} (benign median {d['benign_median']:g}); {d['position']}")
        for f, d in r["categorical"].items():
            lines.append(f"[{cid}.{f}] {d['value']} (share among benign flows {d['benign_share']:.1%})")
        lines.append(f"[{cid}.typical] within normal benign range: {', '.join(typical) or 'none'}")
        return "\n".join(lines)
    if name == "explain_prediction":
        if not shap_scale_line:  # prompt v1
            lines = [f"[{cid}] SHAP explanation for class {r['explained_class']} (positive pushes towards it, negative away)"]
        else:
            lines = [f"[{cid}] SHAP explanation for class {r['explained_class']}; scale: LightGBM raw margin (softmax logit) "
                 f"for that class, base value {r['base_value']:g}, model margin {r['model_margin']:g}; "
                 f"positive contributions push towards the class, negative away"]
        for d in r["supporting"] + r["opposing"]:
            lines.append(f"[{cid}.{d['feature']}] value {d['value']}, contribution {d['contribution']:+g}")
        return "\n".join(lines)
    return "\n".join(f"[{p['passage_id']}] ({p['source_title']}) {p['text']}" for p in r["passages"])

def investigate(record_id, model=MODEL, think=None, prompt_version=PROMPT_VERSION):
    P = PROMPTS[prompt_version]
    trace = Trace(record_id, model)
    trace.log("start", record_id=record_id, model=model, think=think, options=OPTIONS, final_options=FINAL_OPTIONS,
              budgets={"tool_calls": MAX_TOOL_CALLS, "llm_turns": MAX_LLM_TURNS,
                       "total_tokens": MAX_TOTAL_TOKENS, "seconds": MAX_SECONDS},
              required_tools=REQUIRED_TOOLS, prompt_version=prompt_version, system_prompt=P["system"], final_prompt=P["final"])
    t_start = time.perf_counter()
    messages = [{"role": "system", "content": P["system"]},
                {"role": "user", "content": f"Investigate flow record {record_id}."}]
    calls, llm = [], []
    shown_ids = []   # every evidence ID the model was shown in this run (for the validator)
    reminded = False
    extra_used = False   # one optional extra call after the required tools, for conflicting evidence

    def finish(status, assessment=None, **extra):
        out = {"investigation_id": trace.investigation_id, "trace_file": str(trace.path), "record_id": record_id,
               "model": model, "status": status, "complete": status == "complete", "calls": calls,
               "llm_calls": llm, "shown_evidence_ids": shown_ids, "reminded": reminded, "extra_call_used": extra_used,
               "prompt_version": prompt_version,
               "assessment": assessment, **extra}
        trace.log("end", status=status, complete=out["complete"], reminded=reminded, **extra)
        return out

    while True:
        tokens = sum((x["prompt_tokens"] or 0) + (x["output_tokens"] or 0) for x in llm)
        if len(llm) >= MAX_LLM_TURNS:
            return finish("stopped", stop_reason="budget_exhausted: llm turns")
        if tokens >= MAX_TOTAL_TOKENS:
            return finish("stopped", stop_reason="budget_exhausted: tokens")
        if time.perf_counter() - t_start >= MAX_SECONDS:
            return finish("stopped", stop_reason="budget_exhausted: time")
        r = _chat(model, messages, llm, trace, "tool_turn", think, tools=SCHEMAS)
        tcs = r.message.tool_calls or []
        messages.append({"role": "assistant", "content": r.message.content or "", "tool_calls": tcs[:1]})
        for tc in tcs[1:]:
            skipped = {"call_id": None, "tool": tc.function.name, "args": tc.function.arguments,
                       "status": "skipped: one tool per turn", "seconds": 0}
            calls.append(skipped)
            trace.log("tool_skipped", **skipped)
        if not tcs:
            used = {c["tool"] for c in calls if c["status"] in SUCCESS}
            missing = [t for t in REQUIRED_TOOLS if t not in used]
            if missing and not reminded:
                reminded = True
                text = "Before concluding, call these required tools: " + ", ".join(missing) + "."
                messages.append({"role": "user", "content": text})
                trace.log("reminder", missing_tools=missing, text=text)
                continue
            if missing:
                return finish("incomplete", missing_tools=missing)
            assessment, valid = final_assessment(model, messages, llm, trace, think, P["final"], P.get("schema"))
            return finish("complete" if valid else "invalid_assessment", assessment, missing_tools=[])
        for tc in tcs[:1]:
            executed = sum(1 for c in calls if c["call_id"])
            if executed >= MAX_TOOL_CALLS:
                return finish("stopped", stop_reason="budget_exhausted: tool calls")
            name, args = tc.function.name, tc.function.arguments
            required_done = all(t in {c["tool"] for c in calls if c["status"] in SUCCESS} for t in REQUIRED_TOOLS)
            if required_done and (extra_used or not P["extra_call"]):
                trace.log("extra_call_refused", tool=name, args=args)
                assessment, valid = final_assessment(model, messages[:-1], llm, trace, think, P["final"], P.get("schema"))
                return finish("complete" if valid else "invalid_assessment", assessment, missing_tools=[])
            is_extra = required_done
            extra_used = extra_used or is_extra
            cid = f"C{executed + 1}"
            result, secs = dispatch(name, args)
            shown = brief(name, cid, result, P["shap_scale_line"])
            ids = ID_LINE.findall(shown)
            shown_ids.extend(i for i in ids if i not in shown_ids)
            call = {"call_id": cid, "tool": name, "args": args, "status": result.get("status"), "seconds": secs,
                    "extra": is_extra}
            if is_extra:
                call["reason"] = (r.message.content or "")[:300]
            calls.append(call)
            trace.log("tool_call", **call, result=result, shown_to_model=shown, evidence_ids=ids)
            messages.append({"role": "tool", "tool_name": name, "content": shown})
