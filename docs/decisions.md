# Design decisions

Each entry records one choice, with its reason.

## D-001 One process, from end to end

Monthly budget variance analysis. It comes back every month, it needs both figures and documents, and each of its steps can be checked.

## D-002 A fictional home-goods retailer

Synthetic Home Retail (SHR): 24 stores and a webshop, one currency. Stores give many comparable units and variances of different kinds. All data come from an algorithm; no real company, person or document is in them.

## D-003 The program computes, the model explains

A language model can get a sum wrong and still sound certain. Every figure therefore comes from code. The model refers to a figure by its number and the program fills it in.

## D-004 A cause map in one layer

Business causes point straight to accounts. What the figures already show, such as fewer customers, is not accepted as a cause. The map is a file, [`config/causes.yaml`](../config/causes.yaml); [cause_map.md](cause_map.md) is written from it.

## D-005 Two kinds of evidence from two systems

A document can name a cause that had no effect, and figures can fit several causes. An explanation therefore needs both: a proof that names the cause and figures from another system that fit it.

## D-006 Compared with the budget, last year for reference

The variance is actual minus budget. Last year is shown beside it and helps to recognise a holiday that moved to another month.

## D-007 Down to store contribution

Net sales minus the cost of goods, shrinkage and the store's own costs. Head-office cost is shown separately and not allocated: an allocation key would add variances that no store has caused.

## D-008 Small cases may pass, after the test

Small and well-proven explanations may enter the report without approval and are sampled later. The route starts closed and opens only on the test result; see [controls.md](controls.md).

## D-009 DuckDB, in separate files

One file per purpose: source systems, checked data, agent and approval log, report, hidden answers. The agent can only read the checked data. DuckDB needs no server, so anyone can run the project. It has no user accounts; a company would use the access rights of its own database instead.

## D-010 An own agent loop

The loop that calls the model is part of this project, not a hosted service. The approval step, the log and the tests need full control over every call, and others can run it locally.

## D-011 The model can be replaced

All calls to the model are in one file. A company can connect a model in its own cloud or data centre if it can call tools. Another model means another test.

## D-012 Limits in two steps

A pay rise of 4% costs a medium store about EUR 1,000 a month. One limit for each store would either miss it or, if set lower, report it 24 times. So the 24 stores are first looked at together: over 2% and EUR 10,000. Then each store and the webshop are looked at alone, without the part all stores share: over 5% and EUR 2,000. The shared part is the median of the 24 variances in per cent, because one store with a problem of its own does not move a median. Small variances that add up to over 5% of the year to date and three times the amount are examined too.

The 5% is the lower end of the range in Chen et al. (3.2, p. 567). The other numbers were set on trial data: a year without hidden causes gives almost no case, a year with them about nine store cases a month. The results are in [data.md](data.md).

## D-013 One case is one store in one month

A closed store loses sales and saves cost of goods. Explained account by account, this would be the same story twice. All accounts of a store that pass the limits in a month are therefore one case. What all stores share is one more case a month.

## D-014 A map set by hand, tested against no map

Finding causes by algorithm needs far more months than a budget year has. In Chen et al. a general graph without that step did slightly worse than the model alone; see [methodology.md](methodology.md). So the map has to prove itself: the test includes the model without the map.

## D-015 The effect of a hidden cause is computed

Each cause changes the records, and the program recomputes the ledger before and after. The answer to every case is therefore exact, and nobody has to judge afterwards what the true cause was.

## D-016 Errors that stop the build, and errors that do not

If two systems show different totals, nothing after that can be trusted, so the build stops. A booking in the wrong month or on the wrong account leaves the totals equal. It stays in the data, because a controller would have to find it too.

## D-017 No amount is examined twice

A closed store lowers the sum of the 24 stores too. What a store has in a case of its own is therefore taken out before the sum of all stores is compared with its limits. The company-wide case keeps what touches many stores.

## D-018 Components are not causes

The program splits every variance into components that add up to it, to the cent: quantity, price, mix, returns, hours, kWh, a single invoice. They show the agent where to look. They do not say why, so they are never accepted as a cause.

## D-019 Names instead of figures

Every table and document the agent opens gets a number, and every value in it a name. The agent writes `{E3.2.net_sales_eur}`, and the program puts the figure in. A digit typed by the model is an error, even if it is right. The amount of a cause can only be a computed effect, so the parts of an explanation can be added up and compared with the variance.

## D-020 Nothing from the future

The agent works at the monthly close. It sees what was known 20 days after the month ended, not the following months. Otherwise the test would be easier than the work: a wrong month would show up in the next month's ledger.

## D-021 One correction, then a person

The program sends an explanation back once, with the reasons. A second failure goes to close review. More rounds would teach the model to satisfy the check instead of finding the cause.

## D-022 A fair comparison

The model alone gets the same tools, the same figures and the same prompt without the map. The fixed rules use everything a program can read without understanding text. Both had to be good, because a weak competitor would prove nothing.

## D-023 A true guess is wrong

If the proof is missing, the right answer is "unknown", even if the agent guesses the cause. In a report nobody can tell a lucky guess from an unlucky one.

## D-024 A spending limit in the code

Every paid call is written to a list with its cost. Before each call the program assumes the highest possible price and stops if the limit could be passed. The limit is 0 in the repository, so nobody can start a paid run by accident.

## D-025 A log that shows changes

Each entry carries a hash of its content and of the entry before. A changed, removed or inserted entry breaks the chain. This shows a change, it does not prevent it: whoever owns the file could write a new one. A company would keep the log in a database where nobody may change entries.

## D-026 Another model may step in, but it does not count

If the chosen model declines a request, the provider may let another of its models answer. The log records which model answered. In the test such cases are left out, because the result belongs to the chosen model.

## D-027 A wrong first day matters only until the month of the change

This rule was changed after the first five paid cases and before any model had seen a test case. In one case a note said that a competitor opened in February; the figures showed the change in April. The case was September. The agent named the competitor, which was the true cause, and was graded "wrong" because it had not reported the difference in the first day. In September this difference no longer matters: the note and the figures both say that the shop is open. Such a case now counts as proven. Three of the eight conflict cases of the test had the same fault, so the test cases were drawn again.

The change helps the agent in the case that showed the fault, so both results are given in [evaluation.md](evaluation.md). It holds for all three ways. With the new draw, the fixed rules went from 45 to 43 of 60.

## D-028 The model alone must not lose by a formality

Two rules were changed after the development cases and before any model had seen a test case. The model alone lost two of 20 cases, and both losses were partly the fault of the test. In one it had named the right cause in the text, but the amount had a wrong reference; without the check nobody sends it back. Naming the cause now counts, in all three ways. In the other it listed the overtime during a promotion as a cause of its own. The cause map counts this as part of the promotion, but the model alone does not see the map. The rule "name the event that started it, not what followed from it" now stands in the part of the prompt that both ways share.

Both changes help the competitor of this project.

## D-029 The automatic route stays closed

This was decided after the test. No explanation that would have passed was wrong, but it was one case of 60. One case proves nothing, and an open route would save almost no work: even with perfect answers only two of the 60 cases are small and clear enough to pass. So a person approves every case. To open the route later, the limits would have to be wider, and they would have to be tested on new cases.

## D-030 One case, one decision

The approver works on a page that shows the variance, the explanation and the documents of one case, and takes one decision. There is no button for several cases. The approver can write another text and withdraw a cause; its amount then counts as not explained. A returned case goes back to the agent with the approver's note, and both versions stay on file. The page runs on the approver's own computer. With `--phone` it can also be reached from a phone in the same private network, with a key in the link. That connection is not encrypted, so it is for a demonstration at home; a company would put the page behind its own sign-in.

## D-031 The report accounts for every euro

The program writes the report, not the model. It splits each variance into four parts: approved causes, not explained, waiting for approval, and below the limits. For every account and month they must add up to the variance, to the cent, or there is no report. The reader can therefore see how much is not known. Where the approver wrote the text, none of the agent's words remain.

## D-032 The answers stay closed until the last decision

The demonstration quarter is approved without knowing the answers. `bva compare` opens them only when every case is decided. This is a rule in the program, not a lock: whoever owns the files can open them.

## D-033 A fault found in the demonstration quarter

In one of the 30 explanations of the demonstration quarter a piece of the program's own notation stood in the text: `{D05540|abs}`. The model had written a name without a value, and the check let it through. No figure was wrong. In the 100 runs of the test it had not happened, so the results do not change. The check now sends such a text back. The explanation was not touched. It was then approved as it stood, so the notation can be seen in the report for November.

## D-034 The approval of December was not a review

The log shows the time of every decision. The ten cases of October took about eight minutes and those of November sixteen. The ten cases of December were approved within 56 seconds, about six seconds each. Nobody reads an explanation and its documents in that time. The decisions stand as they are, and the demonstration does not count December as reviewed by a person.

Two controls did not prevent this. There is no button for several cases, but one case after the other can be waved through as well. A close review needs a reason, but the program accepts the word "Approved" as one. A company should therefore look at the time between decisions and let a second person sample what was approved. The program does not do this yet.

## D-035 An amendment needs other words

In the demonstration one case was marked as amended while its text stayed that of the agent. The report then named the approver as the author. Now the program refuses an amendment without a change, and the report names as author whoever wrote the words.

## D-036 The dashboard shows one quarter, from two small tables

All three charts show October to December. If the accounts covered the full year and the causes only one quarter, the charts would not add up to the same amount, and a reader could not tell why. What is not explained is EUR +9,101 in total, but that is EUR 35,390 better and EUR 26,289 worse than the budget in different cases. One bar would hide most of it, so there are two. The program gives Tableau only two tables with what the charts need; documents, decisions and the log stay in the databases. The charts are built by hand in Tableau, so that their author can explain and change them.

## D-037 A website of its own, which replays the run

The project has its own website in `web/`. It shows the 30 recorded cases, the test and the method. The agent itself is not online: that would need a key, would cost money with every visitor, and would show something else each time. Every figure on the pages comes from one file that the program writes (`bva export-web`), and a test compares the copies. The look follows the notation of the report: an outlined bar is the budget, a solid one the actual figure. A visitor decides on a case before seeing the answer, because the decision is the part that matters. The site works on an address of its own or below a path of another site.

## D-038 The project delivers tables, a BI tool only reads them

The project ends with two small tables in `bi/data/`, checked against the report database. A BI tool reads them and never changes a figure. So the look can change without touching the figures, and another BI tool can read the same tables. A company would write the two tables to its data warehouse and let its own BI tool read them. The reports name the versions of prompt and rules from the log, that is, those the explanations were made with.

## D-039 The database is compared with published designs

The analysis database was compared table by table with four public sources: a paper on database design, a retail benchmark, a paper on financial planning and a guidance note of the OECD. 16 of 23 business tables have a counterpart; the other seven are the project's own. The list with the reasons is in [database_design.md](database_design.md).
