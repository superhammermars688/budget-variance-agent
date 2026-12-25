# The test

Does the agent find the right cause, and does it say so when it cannot? The data are synthetic and the causes were hidden by a program, so every case has a known answer and a program does the grading. The settings are in [`config/evaluation.yaml`](../config/evaluation.yaml).

## Three ways, the same cases

| Way | What it has |
|---|---|
| Rules alone | Fixed rules on every figure and on the kind, date and unit of each document. They do not read the text of a document |
| Model alone | The language model with all tools and the names of the causes. No cause map, no rules for evidence, no check by the program |
| Model, cause map and check | This project |

The two prompts are one file. For the model alone, only the parts about the map are taken out. In all three ways the program computes the figures, and the same rules decide which cases need a close review.

The rules are meant to be a serious competitor. They were improved on the development cases, not on the test cases.

## The cases

The cases come from six other companies: same assumptions, other random numbers. Two companies are for development, four for the test. In them, evidence is missing or does not fit more often than in the demonstration.

| Kind | Development | Test | What is right |
|---|---|---|---|
| One cause | 8 | 24 | The cause is named |
| Two causes | 4 | 12 | Both are named |
| Evidence in conflict in the month of the case | 2 | 8 | The conflict is reported, or the cause stays open |
| Distracting notes | 2 | 4 | The cause is named; the other notes are ignored |
| Cause not on the map | 2 | 6 | "Unknown" |
| Proof missing | 2 | 6 | "Unknown", even if the guess would be true |
| Together | 20 | 60 | |

Each of the 22 causes can be proven in at least two test cases. The seeds of the test companies were chosen for that, before any model had seen them. The development cases may be used to improve the prompt. The test cases are run once, when the prompt is final; 20 of them are run three times to see whether the answer is stable.

## What is measured

- **Right, incomplete or wrong.** Wrong means that something false is said: a cause that did not do it, a cause without proof, or a conflict that went unnoticed. Incomplete means that nothing false is said but a cause that could be proven is missing.
- **Wrong and not flagged.** The most important figure: wrong explanations that were not sent to close review. A busy approver is most likely to miss these.
- **Money at the right cause.** The share of the amount to explain that was given to the right cause, or rightly left open.
- **Would pass automatically, and wrong among these.** This decides whether the automatic route may be opened.
- **Time and cost** for each case.

Shares are given with a 95% interval (Wilson), because 60 cases are few. If the provider answered with another model than the chosen one, the case is not counted.

## The test of the test

Before any paid run, two scripted models went through the whole process: tools, check, route and grading.

| | Right | Money at the right cause |
|---|---|---|
| Knows the hidden answers | 60 of 60 | 95% |
| Always answers "unknown" | 20 of 60 | 35% |

The first line shows that every cause can be proven with the tools the agent has. It does not reach 100% of the money, because two causes on the same days cannot be measured apart exactly. The second line is the floor: about a third of the cases have no provable cause on purpose, so an agent that always gives up is right there. A result is only good if it is far above this line.

## Result

60 test cases, 25 December 2026, `claude-opus-5-6`. Prompt, rules and cases were fixed before the run and not changed after it. Two checks were added to the program later ([decisions.md](decisions.md), D-033 and D-035); they do not change the results of the test.

| | Rules alone | Model alone | Model, cause map and check |
|---|---|---|---|
| Right | 43 of 60 (59% to 81%) | 59 of 60 (91% to 100%) | 58 of 60 (89% to 99%) |
| Incomplete | 10 | 1 | 2 |
| Wrong | 7 | 0 | 0 |
| **Wrong and not flagged** | **5 of 60 (4% to 18%)** | **0 of 60 (0% to 6%)** | **0 of 60 (0% to 6%)** |
| Money at the right cause | 77% | 94% | 93% |
| Sent to close review | 34 | 29 | 30 |
| Would pass automatically | 3, of which 1 wrong | 2, none wrong | 1, not wrong |
| Time per case, median | under 1 s | 19 s | 19 s |
| Cost per case | none | USD 0.12 | USD 0.12 |

Right, by kind of case:

| | Rules alone | Model alone | Model, cause map and check |
|---|---|---|---|
| One cause | 19 of 24 | 24 of 24 | 24 of 24 |
| Two causes | 7 of 12 | 11 of 12 | 10 of 12 |
| Evidence in conflict | 4 of 8 | 8 of 8 | 8 of 8 |
| Distracting notes | 2 of 4 | 4 of 4 | 4 of 4 |
| Cause not on the map | 6 of 6 | 6 of 6 | 6 of 6 |
| Proof missing | 5 of 6 | 6 of 6 | 6 of 6 |

**The model is clearly better than fixed rules.** In 15 cases this project was right and the rules were not; there was no case the other way round.

**The cause map and the check did not make the model more accurate.** Without them it was as good, with one case more right. This agrees with Chen et al. (2026, p. 570-571), where a general knowledge graph without causal discovery did not help either. The test is also too easy to separate the two: both are near the top.

**What the check does.** It sent back 11 of 100 explanations: money counted twice, a typed figure, a wrong reference, or a store note where the map asks for a record. All 11 passed on the second try. Of the 60 explanations of the model alone, 4 kept a fault of the first three kinds or left an open amount without a word. So the check makes the explanations uniform and traceable. That is a reason of control, not of accuracy.

**What was missed.** Two causes in 60 cases, both times a competitor that had opened months earlier. In one case the agent had seen the note and judged that the effect had faded. One of the two went to normal approval.

**Stability.** 20 cases were run three times. 19 gave the same causes and the same verdict each time. In the last one, two runs named a small second cause and one did not; all three were right.

**The automatic route is closed.** Only one of 60 cases would have used it. No mistake in one case says nothing about its safety.

## The demonstration quarter

October to December 2026 of the demonstration company: 30 cases. The agent explained them, one person approved them without knowing the answers, and only then the answers were opened. The last hash of the log was noted before. The data are generated, so December could be closed before its real end.

| | |
|---|---|
| Right | 29 of 30 (83% to 99%) |
| Incomplete | 1 |
| Wrong | 0 of 30 (0% to 11%) |
| Money at the right cause | 94% |
| Sent to close review | 10, among them the incomplete one |
| Would pass automatically | 1, not wrong |
| Cost | USD 3.35, and USD 0.16 for one returned case |

**The missed cause was again a competitor.** A shop had opened in June. A store note from May named it, but with an opening date five weeks too early. The agent described the note and the contradiction, did not accept the note as proof and left the cause open. Over the test and the demonstration, 87 of 90 cases are right, and all three misses are competitors that had opened months earlier. This is the known weak point of the agent.

**The approval changed no result.** 28 explanations were approved at once. One was marked as amended, but its text was left as it was. One was returned, because 493 missing pieces of storage seemed too many. The first explanation was right. The second answered the doubt: the store had counted twice, and the ledger shows the same amount. The doubt was reasonable all the same, because the store sells about 500 such pieces in a month. The invented loss is too large to be realistic.

**The program pointed at the right case, and nobody looked.** The incomplete explanation had been sent to close review with the reason "evidence in conflict". It was one of the ten December cases approved within 56 seconds ([decisions.md](decisions.md), D-034). A person who had read it would have found the new competitor in the text and could have called the store.

## The first paid run

Five development cases, this project only, 25 December 2026: USD 0.61 for all five, 9 to 32 seconds each. Three were graded right, one incomplete and one wrong. The wrong one led to a correction of the test itself ([decisions.md](decisions.md), D-027); by the corrected standard it is right. Five cases say what a case costs. They do not say how good the agent is.

## The development cases

All 20 development cases, both ways with the model, 25 December 2026, USD 4.96:

| | Rules alone | Model alone | Model, cause map and check |
|---|---|---|---|
| Right | 16 of 20 | 19 of 20 | 20 of 20 |
| Incomplete | 3 | 0 | 0 |
| Wrong | 1 | 1 | 0 |
| Wrong and not flagged | 0 | 0 | 0 |
| Money at the right cause | 79% | 95% | 95% |

This is not the result of the project. The prompt was improved on some of these cases, so the figures are too good, and one case more or less proves nothing. The model alone was first graded 18 of 20; it had named a cause without a usable amount, which now counts as named (D-028).

## Limits

- **The test is easy in one respect.** The documents are short, clean and in English, and most of them name the event. Real ones are longer and often unclear, so the shares above must not be expected in a company.
- The data, the cause map, the rules and the grading have the same author.
- The program grades causes and amounts, not the wording. Twelve explanations drawn at random were read in full; no false statement was found.
- No comparison with the work of people was made, so nothing is said about hours saved.
- The approval log and the runs of the development cases are not in this repository.
