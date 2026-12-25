# Using it in a company

This project runs on one computer with invented data. This page says what a company would keep, what it would replace, and what it would have to test again. None of it has been done yet.

## What stays, what changes

| Part | Here | In a company | Where |
|---|---|---|---|
| Method | Compute, look for the cause, check, approve | Stays | [methodology.md](methodology.md) |
| Cause map | 22 causes of a home-goods retailer | Written with the people who run the business | `config/causes.yaml` |
| Limits | 5% and EUR 2,000 for a store | Set by the head of finance | `config/policy.yaml` |
| Source data | Six simulated systems | Ledger, till, warehouse, roster, contracts, budget | `src/bva/db/build.py`, `config/mapping.yaml` |
| Database | DuckDB files | The company's own database with user accounts | `src/bva/db/` |
| Model | Claude, by its API | Any model that can call tools and that the company may use | `src/bva/agent/model.py` |
| Approval page | On one computer, no sign-in | Behind the company's sign-in | `src/bva/control/review.py` |
| Report | Web page and Tableau | The company's own reporting tool, reading the same two tables | `src/bva/export/` |

## In which order

1. **Connect the data.** Start with the ledger, the budget and one operating system, for a few stores. Map the codes and reconcile the totals. If the till and the ledger do not agree, there is no point in asking an agent why sales are down.
2. **Draw the cause map.** One page: which event moves which account, in which direction, and which record proves it. A cause without a record cannot be proven, so this also shows which data are missing.
3. **Collect past cases.** Take months that are closed and whose causes are known. They are the test. Invented cases cannot replace them, because real documents are longer and less clear.
4. **Test in silence.** The agent works on past months and nobody uses the result. Compare it with the known causes and with simple rules. Stop here if the rules are as good.
5. **Run in parallel.** For at least one monthly close, the usual process stays in charge and the agent runs beside it. Look at every difference between the two.
6. **Go live with full approval.** A person approves every explanation. The automatic route stays closed until many cases of the company itself, not of this project, show that it is safe.

## Change the model

Only `model.py` knows the provider. Another model needs a class with the same three methods. `start` opens a conversation with the instructions and the tools, `send` passes a message on and returns the reply with its tool calls, `again` repeats a request whose reply could not be used. One line in `cli.py` chooses the class. This includes models in the company's own cloud account or on its own servers.

Only `claude-opus-5-6` was tested. Another model, or a new version of the same one, needs the whole test again: `bva eval`. The log records the model, the prompt and the rules of every run.

## Change the database

DuckDB needs no server, so anyone can repeat this project. It has no user accounts. Here the agent gets a read-only connection to one file, and the answers and approvals are in other files. A company would use the rights of its database instead:

| Account | May read | May write |
|---|---|---|
| Loading program | Source systems | Analysis tables |
| Agent | Analysis tables | Nothing |
| Control program | Analysis tables, explanations | Explanations, decisions, log (add only) |
| Report | Approved results | Report tables |

The agent does not write SQL. It calls fixed queries, most of them in `queries.py`. These, and a few in `calc/`, `control/` and `export/`, have to be adapted to the SQL of the new database.

## What the demonstration taught

- **Two people.** Whoever sets the limits must not approve. In the demonstration one person did both.
- **Watch how fast approvals are given.** Ten cases were approved in 56 seconds, and the one incomplete explanation was among them ([D-034](decisions.md)). A company should set a minimum of care: look at the time between decisions, and let a second person read a sample. The program does not do this yet.
- **Old events are the weak point.** All three misses in 90 cases are a competitor that had opened months earlier. A list of such events, kept by the store managers, would help more than a better model.
- **A company without records gets "unknown".** That is the right answer, but not a useful one.

## What is not known

No real data were used, no work of people was compared, and no company has run this. So there is no figure here for hours saved or for accuracy outside the test. The model cost about USD 0.12 per case in the test; the cost of connecting and maintaining real systems is far higher and depends on the company.

Before personal data come near the agent, read [privacy.md](privacy.md).
