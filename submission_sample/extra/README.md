# Extra sample investigations

Two further investigations copied unchanged from the frozen test run (prompt v4, repeat 1), chosen by this rule,
written before choosing:

1. **Correct benign case:** the first case in `eval/test_cases.csv` order whose true class is benign and that the
   efficient configuration (qwen3:1.7b) labelled benign.
2. **Error case:** the first case in `eval/test_cases.csv` order whose true class is benign and that the baseline
   configuration (qwen3:4b-instruct-2507) labelled as an attack (a false alarm).

Each folder holds the readable incident report, the machine-readable assessment and the matching trace.
Nothing was rerun or edited. The manual audit notes for these cases are in `results/audit.csv`.
