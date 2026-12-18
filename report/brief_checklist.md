# Brief item -> where it is in the report

| Brief item | Where |
|---|---|
| **Part 1** dataset version, files, sampling | 3 Data preparation (version 4, Network_Dataset.csv, no sampling; SHA in repo) |
| benign + at least 3 attack classes, class distribution | 3 Data preparation (classes + why); Appendix B table |
| missing values, categorical features, imbalance | 3 Data preparation ("-" kept, ordinal encoder, class weights) |
| train/val/test, preprocessing + benign reference on train only | 3 Data preparation (last sentences) |
| leakage-limiting split | 3 Data preparation (dedup before split; no timestamps -> random stratified) |
| lightweight detector, justified | 3 Detector (pre-set rule, LightGBM 1.4 MB) |
| accuracy, precision, recall, macro F1, per-class F1, confusion matrix | 4 Detector metrics + Table "test"; confusion in Appendix A |
| keep predictions + class scores; no labels to agent | 3 Detector (saved); 3 Data preparation (labels/IPs never shown) |
| **Part 2** objective, tool descriptions, architecture, schemas, final format | 3 Agent harness + Tools + architecture figure |
| agent chooses tool order / arguments | 3 Agent harness |
| incomplete/conflicting evidence -> extra call or insufficient evidence | 4 Diagnostic experiment (R000119 -> insufficient evidence) |
| limits on calls, tokens, duration; failure / invalid input / budget behaviour | 3 Agent harness (8 calls, 12 turns, 40k tokens, 900 s; errors, reminder, incomplete) |
| 4 tools incl. detector, with returned evidence | 3 Tools |
| failed calls kept, incomplete when evidence missing | 3 Agent harness |
| open models, licences, versions, params, quantisation, prompts, settings, hardware | 3 Efficiency improvement + Agent harness (prompts/settings in repo) |
| knowledge sources + retrieval method | 3 Knowledge collection |
| **Part 3** trace fields (investigation ID, call ID, tool, args, timestamp, status, duration, result) | 3 Evidence trace |
| evidence IDs | 3 Evidence trace |
| JSONL + rerun command | 3 Evidence trace; README |
| validation: required tools + IDs resolve; caching marked | 3 Validation; 3 Evidence trace ("no results are cached") |
| structured assessment + readable incident report | 3 Agent harness (last sentence); sample in repo |
| **Part 4** 20+ held-out cases, hard cases, selection explained | 4 Agent evaluation |
| accuracy, macro F1, FPR, abstention/incomplete, how undecided counted, coverage | 4 Agent evaluation + agent table |
| tools completed, references resolved, unsupported-claim rate (defined) | agent table; definition in 2 Criteria |
| manual audit benign / attack / difficult | 4 Justification audits + audit table |
| evidence-removal / tool-failure experiment, labelled separately | 4 Diagnostic experiment + table |
| efficiency change, same cases + hardware, what changed, quality loss | 3 Efficiency improvement; 4 Quality-resource comparison |
| latency, tokens in/out, tool + LLM calls, peak memory | efficiency table |
| energy per investigation, method, measured vs modelled, repeats + variation | 3 Efficiency improvement; efficiency table (2 repeats, sd) |
| setup/training separately; warm-up/cache; CPU; boundary | 4 Quality-resource (9 s / 245 J; Appendix table); 3 Efficiency (untimed load, CPU, whole machine) |
| quality-resource trade-off explained | 4 Quality-resource + figure; 5 Lessons |
| **Part 6.1** intro, background, methodology (+ figure), results, discussion (5 points) | section headings use the brief's words |
