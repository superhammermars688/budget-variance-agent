# Controls

An agent that writes explanations for a monthly report can invent a reason, misread a document or repeat a weak argument with confidence. The table names the risk, the control and the passage in the COSO guidance (Emett et al., 2026) it follows; "own rule" means that the control was added for this project. The limits are in [`config/policy.yaml`](../config/policy.yaml). A case is one store in one month; its size is that of its largest variance.

| Risk | Control | COSO |
|---|---|---|
| A figure is made up | The agent never writes a figure. It writes the name of a computed value and the program puts the value in; a typed digit is rejected | p. 14, hallucination guardrails |
| A reason is made up | Only causes from the cause map; proof and support from two different systems; the program checks that the agent opened the evidence in this run | p. 14, citations for all material outputs |
| A document contains an instruction to the agent | The agent can only read and submit. It has no tool to write, send or approve, and the prompt treats documents as evidence only | own rule |
| The agent is unsure and does not say so | Fixed rules decide which explanations need a close review. The confidence stated by the model is not used | p. 14, extra review below an acceptable level |
| Wrong data come in | Codes are matched and totals reconciled before the agent starts; one cent of difference stops the build ([data.md](data.md)) | p. 12, data transformation and integration |
| Someone changes the rules and approves the result | Two roles with separate rights: the configurer changes limits, causes and prompt; the approver decides on explanations | p. 14, separation of duties |
| A changed prompt or limit goes unnoticed | Every run records the version of the prompt, the rules and the model | p. 14, change control; p. 25, versions in the memo |
| Reviewers wave everything through | One case at a time, on a page that shows the documents; no bulk approval; a reason is required to amend, to return and in every close review; decisions stay in the log | p. 25, automation bias, capture of dissent |
| Something enters the report that nobody approved | The program writes the report from approved explanations only. An amount without an approved cause is shown as not explained, waiting or not examined, and all parts must add up to the variance | own rule |
| The log is changed later | Every entry is sealed with the one before; `bva log` finds a changed or missing entry | own rule |
| Costs run away | A limit in the program; every call is recorded before the next one | own rule |
| It works in the demonstration only | Tests on cases with a known answer, against fixed rules alone and the model alone ([evaluation.md](evaluation.md)) | p. 14, performance testing, benchmark algorithms |

## Three ways after the check

```
                      explanation checked by the program
                                     |
        +----------------------------+----------------------------+
        |                            |                            |
  automatic route              normal approval              close review
  all of:                      everything else              one of:
  - up to 1.5 x the limit      a person approves,           - cause unknown
  - 90% explained              amends or returns            - evidence in conflict
  - 2 systems cited                                         - under 80% explained
  - first check passed                                      - over 3 x the limit
  passes, sampled later                                     - failed the check twice
                                                            a person opens the
                                                            documents and decides
```

**The automatic route is closed.** It may be opened only if, in the test, not one explanation that would have passed was wrong. In the test only one of 60 explanations met all conditions. It was right, but one case is no proof, so a person approves everything ([D-029](decisions.md)). COSO describes the same pattern for automatic posting: post above a validated limit, send the rest to a person, sample after a change (p. 14).

**Sampling.** In the first three months a person reviews everything that passed. After that 20% a month, at least three. One wrong explanation closes the route, and everything that passed in that month is reviewed (p. 17, triggers and remediation).

**Always a person.** A booking in the wrong month, a booking on the wrong account and an error in the budget lead to a correction, so they never pass automatically.

**What the controls do not stop.** In the demonstration the ten cases of December were approved in under a minute. The log shows it, but nothing prevented it ([D-034](decisions.md)).

**One person, two roles.** In the demonstration one person holds both roles. In a company they must be two people.
