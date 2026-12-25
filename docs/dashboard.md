# The dashboard

This page describes the Tableau dashboard of the demonstration quarter, October to December 2026. It is published on [Tableau Public](https://public.tableau.com/views/Budgetvariancereport/Budgetvariancereport?:showVizHome=no); this repository holds its data. The dashboard reads approved explanations only. The notation follows IBCS 2.0, the International Business Communication Standards (CC BY-SA 4.0).

| Chart | Question | Form |
|---|---|---|
| 1 From budget to actual | Which accounts make the difference? | Vertical variance waterfall: store contribution in the budget at the top, one bar per account, actual contribution at the bottom (EX 1.1, p. 112) |
| 2 Where | Which stores? | One bar per store and one for the webshop, sorted (UN 3.3) |
| 3 Why | Which approved causes? | One bar per cause; what has no approved cause is grey and has its own bars. "Not explained" has two, one for the cases that ended better than the budget and one for those that ended worse |

A filter selects the month in all three charts. A click on a store shows its accounts in chart 1. Chart 3 does not follow the store: causes such as the pay rise were examined once for the whole company, and a split by store would be an invented figure. A click on a cause offers a link to its case on the website of the project, with the evidence and the decision. In a single month every named cause belongs to one case. Where a bar covers several cases, or none, the link opens the list of cases.

All three charts add up to the same difference, EUR -442,774. The program compares them to the cent before it writes the files.

## The data

`bva report` writes two tables for the dashboard into `report.duckdb`, `bva export-tableau` writes the same tables as CSV files into [`bi/data/`](../bi/README.md). A dashboard on the web uses the files. Tableau Desktop can also open the database itself.

| Table | One row is | Rows |
|---|---|---|
| `dashboard_accounts` | an account of a store in a month: budget, actual, effect on the contribution; plus one row each for the budget and the actual total | 825 |
| `dashboard_reasons` | a cause of a case and its effect on the contribution | 132 |

The workbook is not in this repository, but it can be downloaded from Tableau Public. It reads these files as they are and never changes a figure ([D-038](decisions.md)).

A published dashboard is listed in `web/data/dashboards.json` with its address and picture, and the website then has a page for it. The same dashboard in a second tool, from the same rows, appears there behind a switch.

## Notation

| Rule | Here | IBCS 2.0 |
|---|---|---|
| Actual, budget and last year look different | Actual solid dark, budget outlined; last year, in the monthly report only, solid light | UN 3.2, p. 42 |
| Short names | AC actual, BU budget, PY last year | UN 3.2, p. 42 |
| Variances carry a sign | +13 or -13 | UN 4.1, p. 49 |
| Colour means effect, not direction | Green helps the store contribution, red harms it. Higher cost is red, higher sales are green. A blue-green is used for readers with colour deficiency | UN 4.1, p. 51 |
| The title says what, not how it went | Company, measure, unit, period | UN 2.2, p. 28 |
| Values are read from labels, not from grid lines | Each bar carries its amount | SI 3.1, p. 19 |
| The source is on the page | "Synthetic data" and the project | SA 4.4, p. 84 |

One rule is not kept: the bars of the three charts have their own scales (CH 4.1, p. 72, asks for the same scale). On the scale of the budget total the causes would be too small to see. The labels carry the amounts.

IBCS 2.0 states that its notation part is in line with ISO 24896 "Notation for business reporting". The ISO text itself was not used here.
