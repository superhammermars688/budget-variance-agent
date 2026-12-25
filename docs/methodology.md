# Method

The project follows one finance process from end to end: every month the actual figures are compared with the budget, the important variances are explained, and a responsible person approves the explanations.

Three published sources carry it. Each has one task.

| Source | Task in this project |
|---|---|
| Peffers et al. (2007), design science research | The way of working: problem, objectives, design, demonstration, evaluation, communication |
| Chen et al. (2026), Causal-LLM | The way to a cause: compute the variance first, then let the language model use only causes from a map |
| Emett et al. (2026), COSO guidance on generative AI | The controls: evidence, separation of duties, change control, review, testing |

The charts of the monthly report follow IBCS 2.0; see [dashboard.md](dashboard.md).

## Eight steps

Each step rests on a source and on practical experience in finance and IT.

| Step | What happens | Source | Experience behind it | Control point |
|---|---|---|---|---|
| 1 Set the rules | Scope, limits, who approves | Peffers, activities 1 and 2, p. 52-55 | Monthly budget reviews | Rules are in `config/policy.yaml`; a change is logged |
| 2 Bring the data together | Budget, ledger, sales, warehouse, roster and documents become one checked database | Chen, 3.2, p. 567; COSO, p. 12 | Data standards across seven or more systems | A total that does not agree stops the run |
| 3 Compute the variances | The program computes every figure and selects what matters | Chen, 3.2, p. 567: 5-10% of the budget | Budgets and rolling forecasts | The language model does no arithmetic |
| 4 Look for the cause | At the monthly close, the agent checks records and documents against the cause map | Chen, 3.4 and 3.5, p. 569 | Store budgets: sales, cost of goods, staff, marketing, freight | Only causes from the map; otherwise "cause unknown" |
| 5 Write the explanation | A short text; every cause names its evidence | COSO, p. 14: citations | Reviewing the variance explanations of departments | The program checks cause, evidence, direction and amount |
| 6 Approve | A person approves, amends or returns it. Small, well-proven cases may pass and are sampled later | COSO, p. 14: separation of duties, posting above a validated limit | Managing finance and IT together | Whoever changes the rules should not approve |
| 7 Report | Approved results go to the dashboard | Peffers, activity 6, p. 56; IBCS 2.0 | Monthly budget reviews | Totals agree with the database |
| 8 Test | Cases with a known answer, before use | Peffers, activities 4 and 5, p. 55-56; COSO, p. 14: performance testing | Going live after one month of parallel running | Results are published, good or bad |

The knowledge of causal graphs behind step 4 comes from a course on causal inference in the MSc Computer Science at Leiden University.

## What is taken from Causal-LLM, and what is not

Taken:

- the order: variance first, cause second;
- the limit that starts an analysis, "typically 5-10% of budgeted value" (3.2, p. 567);
- the restriction of the language model to relationships in the graph, with every other claim flagged for human review (3.4, p. 569).

Changed:

- **The map is set by hand.** The paper lets the PC algorithm find causal links in 24 months of data on 150 variables (3.3, p. 567-568). Here a year has 12 months, too few for reliable links.
- **One layer.** The paper scores paths through several variables. Here a business cause points straight to an account, which a reviewer can check at a glance.
- **Fixed limits instead of a score.** The way of an explanation depends on amounts and evidence, not on the confidence of the model.

**One result of the paper is a warning for a map set by hand.** When the authors remove the causal discovery and keep only the general knowledge graph, the accuracy is 0.73. The language model without any graph reaches 0.76, the full system 0.87 (4.5, p. 570-571). Their explanation: a general graph may not fit the actual data and can add noise. The map of this project is specific to one company and its accounts, but that does not prove that it helps. The test therefore compares three ways on the same cases: fixed rules alone, the model alone, and both together. The result is published either way in [evaluation.md](evaluation.md): in this test too, the map did not make the model more accurate.

The accuracy figures of the paper say nothing about this project. They come from 240 cases of one manufacturing company with another model (4.1, p. 569-570), and the authors name retail as a field that needs its own map and a new evaluation (5.2, p. 572).

## Where the project stands in the research method

| Activity (Peffers et al., p. 52-56) | In this project |
|---|---|
| 1 Problem and motivation | Explaining variances takes time every month, and a language model alone may invent reasons |
| 2 Objectives | No invented figure, evidence for every explanation, a person decides |
| 3 Design and development | Rules, data, agent, controls |
| 4 Demonstration | One quarter of the synthetic company, reviewed by a person |
| 5 Evaluation | Cases with a known answer, three ways compared |
| 6 Communication | This repository and its website |

## Sources

- Chen, H., Lu, Y., Wei, Y., Lyu, J., Wu, R., & Chen, C. (2026). *Causal-LLM: A Hybrid Framework for Automated Budgetary Variance Diagnosis and Reasoning*. BDICN 2026, Kuala Lumpur, 9-11 January 2026, p. 566-573. ACM. [doi:10.1145/3801228.3801315](https://doi.org/10.1145/3801228.3801315). Sections and pages refer to this version.
- Emett, S., Eulerich, M., Guthrie, J., Pikoos, J., & Wood, D. A. (2026). *Achieving Effective Internal Control Over Generative AI (GenAI)*. COSO. [coso.org](https://www.coso.org/generative-ai).
- IBCS Association (2026). *International Business Communication Standards, version 2.0*. [ibcs.com](https://www.ibcs.com), CC BY-SA 4.0.
- Peffers, K., Tuunanen, T., Rothenberger, M. A., & Chatterjee, S. (2007). A design science research methodology for information systems research. *Journal of Management Information Systems, 24*(3), 45-77. [doi:10.2753/MIS0742-1222240302](https://doi.org/10.2753/MIS0742-1222240302).
