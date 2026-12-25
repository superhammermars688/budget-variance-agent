# Results

Synthetic data. The records behind the figures in [docs/evaluation.md](../docs/evaluation.md).

| File | Content |
|---|---|
| `reports/2026-10.html`, `-11`, `-12` | The three monthly reports of the demonstration quarter, as the program wrote them. Download a file and open it in a browser |
| `demonstration.json` | The same quarter for the website: every case with its figures, what the agent opened, its text, the decision and the hidden answer. Written by `bva export-web` |
| `demonstration_against_answers.txt` | The 30 cases of that quarter: what the agent found and what was approved, against the hidden answers |
| `test/test_both_*.jsonl` | This project on the 60 test cases, 100 runs, because 20 cases were run three times |
| `test/test_model_alone_*.jsonl` | The model without the cause map and the check, 60 runs |
| `test/test_rules.jsonl` | Fixed rules, 60 runs |
| `test/test_frozen.json` | The cases, the versions of prompt and rules, and the time they were fixed, written before the first paid run of the test |

Each line of a `.jsonl` file is one run: the case, the expected and the named causes, the verdict, every query of the agent, its explanation, time and cost.

To compute the tables again without paying for a model:

```bash
mkdir -p data/results && cp results/test/* data/results/
bva eval report --set test
```
