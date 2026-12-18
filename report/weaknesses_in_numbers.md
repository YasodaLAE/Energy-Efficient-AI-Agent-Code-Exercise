# Weaknesses in numbers (frozen test run 1, prompt v4, 25 cases per config)

Facts to build the Discussion on; write the interpretation in your own words.

## baseline
- alternatives empty / 'none' / 'insufficient_evidence' (lexical check): 25/25
- certainty 'high': 25/25 (cases answered wrongly: 13/25)
- assessments citing at least one knowledge passage: 24/25
- structural unsupported-claim rate (validator, per finding): 26.3%
- investigations with an assessment-level validator problem: 36%
- false-positive rate: 87.5%; agent fixed / broke a detector decision: 0 / 5

## efficient
- alternatives empty / 'none' / 'insufficient_evidence' (lexical check): 25/25
- certainty 'high': 24/25 (cases answered wrongly: 9/25)
- assessments citing at least one knowledge passage: 7/25
- structural unsupported-claim rate (validator, per finding): 25.3%
- investigations with an assessment-level validator problem: 40%
- false-positive rate: 25.0%; agent fixed / broke a detector decision: 1 / 2

## From the manual audit (fill in as cases are audited)
- audited unsupported-claim rate (4 cases, 16 findings, student's judgements in results/audit.csv): 11/16 = 69% (baseline 5/8, efficient 6/8) vs structural validator rate ~26%
- cases audited: efficient R050704 (benign, correct) 3/4; baseline R018657 (sample, dos, correct) 2/4; baseline R050704 (benign -> false alarm) 3/4, decision contradicts its own findings; efficient R039060 (missed probe -> bruteforce) 3/4, no finding describes bruteforce
- alternatives acceptable: 0/4 cases; certainty proportionate: 0/4 cases
- main error types: wrong direction/wording (N), value not in the cited line (I), passage unrelated to the claim (P), claim contradicts SHAP (S), decision not following from findings
- caveat: 4 cases, chosen to cover benign / attack / hard; small sample, not a precise rate

## Other measured limitations
- diagnostic (knowledge tool failing): no unavailable passage cited (0/10 both); baseline names the gap 10/10 but keeps certainty high; efficient never names it and changes 4/10 decisions
- prompt v5 (findings first): fixed baseline false alarms on dev but efficient abstained (6 -> 2 correct); not adopted by the pre-registered rule
- energy readings: machine-wide; CPU measured (Windows EMI), RAM modelled; idle about 11.7 W
- peak memory grows across cases inside the Ollama runner (efficient 2.6 -> 4.7 GB in one run)

## Memory growth (eval rows, Ollama processes)
- efficient (1.7B): peak rises case by case from 2.6 GB to about 4.5-4.7 GB by case 15, then levels off (repeat 1 and repeat 2 the same pattern). Likely the runner's cache filling up; cause not checked.
- baseline (4B): 3.4-4.7 GB throughout, no steady rise.

## Post-hoc v6 alternatives (8 dev cases per model) - DRAFT count, student to confirm by reading results/dev_comparison.jsonl
- filled in every case (8/8 both models), so the lexical gate rule passed.
- when the decision was ATTACK, a concrete benign cause was named: 1.7B 2/6 clearly (network delay / misconfiguration; non-standard port / misconfigured server) + 2/6 only vaguely ("normal traffic"); 4B 2/4 (misconfigured or malformed connection attempt; firewall rules).
- when the decision was BENIGN (1.7B 2, 4B 4), the field restated the benign reasoning instead of giving the other explanation (attack) - the instruction "give a benign explanation" fits only attack decisions.
