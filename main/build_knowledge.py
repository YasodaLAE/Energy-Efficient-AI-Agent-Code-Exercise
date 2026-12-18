"""Build the local knowledge collection: selected MITRE ATT&CK techniques -> knowledge/passages.jsonl"""
import json
import re
import urllib.request
from pathlib import Path
from datetime import date
import hashlib

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "knowledge" / "raw" / "enterprise-attack.json"
URL = "https://raw.githubusercontent.com/mitre/cti/master/enterprise-attack/enterprise-attack.json"
WANTED = ["T1498", "T1498.001", "T1499", "T1499.002", "T1046", "T1595", "T1595.001", "T1110", "T1110.001", "T1499.001"]

if not RAW.exists():
    RAW.parent.mkdir(parents=True, exist_ok=True)
    urllib.request.urlretrieve(URL, RAW)

bundle = json.loads(RAW.read_text(encoding="utf-8"))

matrix = next(o for o in bundle["objects"] if o["type"] == "x-mitre-matrix")
sha = hashlib.sha256(RAW.read_bytes()).hexdigest()[:12]
version = f"mitre/cti master, data modified {matrix['modified'][:10]}, sha256 {sha}, downloaded {date.today()}"
passages = []
for o in bundle["objects"]:
    if o["type"] != "attack-pattern" or o.get("revoked") or o.get("x_mitre_deprecated"):
        continue
    ref = next((r for r in o.get("external_references", []) if r.get("source_name") == "mitre-attack"), None)
    if not ref or ref["external_id"] not in WANTED:
        continue
    text = re.sub(r"\(Citation:[^)]*\)", "", o.get("description", ""))
    text = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", text)
    paras = []
    for line in (l.strip() for l in text.split("\n")):
        if not line:
            continue
        if line.startswith("* "):
            continue  # bullet lists are lists of example services/tools; they matched almost any port query
        else:
            paras.append(line)
    for i, p in enumerate(paras, 1):
        passages.append({"passage_id": f"{ref['external_id']}#p{i}",
                         "source_title": f"MITRE ATT&CK {ref['external_id']}: {o['name']}",
                         "url": ref["url"], "version": version, "text": p})

ZEEK_TAG = "v9.0.2"
ZEEK_RAW = ROOT / "knowledge" / "raw" / f"zeek-conn-{ZEEK_TAG}.zeek"
ZEEK_URL = f"https://raw.githubusercontent.com/zeek/zeek/{ZEEK_TAG}/scripts/base/protocols/conn/main.zeek"
ZEEK_DOC = "https://docs.zeek.org/en/current/scripts/base/protocols/conn/main.zeek.html"
if not ZEEK_RAW.exists():
    urllib.request.urlretrieve(ZEEK_URL, ZEEK_RAW)
lines = ZEEK_RAW.read_text(encoding="utf-8").splitlines()

def doc(a, b):
    return [l.strip().lstrip("#").strip() for l in lines[a:b]]

def zeek(pid, title, text):
    passages.append({"passage_id": pid, "source_title": f"Zeek {ZEEK_TAG} conn.log: {title}",
                     "url": ZEEK_DOC, "version": f"zeek {ZEEK_TAG}", "text": re.sub(r"\s+", " ", text).strip()})

s = next(i for i, l in enumerate(lines) if "Possible *conn_state* values" in l)
e = next(i for i in range(s, len(lines)) if lines[i].strip().startswith("conn_state:"))
block = re.sub(r"\s+", " ", " ".join(doc(s + 1, e)))
for code, meaning in re.findall(r"\* (\w+): (.*?)(?= \* \w+:|$)", block):
    zeek(f"ZEEK-conn_state#{code}", f"connection state {code}", f"Zeek connection state (conn_state) {code}: {meaning}")

hs = next(i for i, l in enumerate(lines) if "Records the state history" in l)
he = next(i for i in range(hs, len(lines)) if lines[i].strip().startswith("history:"))
h = doc(hs, he)
rows = [m.groups() for x in h if (m := re.match(r"^(\S)\s{2,}(\S.*)$", x))]
zeek("ZEEK-history#p1", "history letters", "Zeek connection history letters: " + "; ".join(f"{c} = {m}" for c, m in rows) + ".")
last = max(i for i, x in enumerate(h) if x.startswith("======"))
zeek("ZEEK-history#p2", "history upper and lower case", " ".join(h[last + 1:]))

out = ROOT / "knowledge" / "passages.jsonl"
extra = ROOT / "knowledge" / "extra_passages.jsonl"
for l in extra.read_text(encoding="utf-8").splitlines():
    if l.strip():
        passages.append(json.loads(l))
with out.open("w", encoding="utf-8") as f:
    for p in passages:
        f.write(json.dumps(p) + "\n")
print(len(passages), "passages from", len({p["source_title"] for p in passages}), "sources")
print(version)