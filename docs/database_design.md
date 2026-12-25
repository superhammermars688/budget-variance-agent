# Database design

The overall structure of the analysis database agrees with published designs: 16 of its 23 business tables (70%) have a counterpart in the sources below. The other seven are the project's own. A sales database answers how much; this one must also answer why, and that needs hours, parcels, documents and the basis of the budget.

The first version was designed from the questions of the project. It was then compared with these sources, table by table, and the calendar was added. Table and field names are the project's own. All data are synthetic, see [data.md](data.md).

## The overall design

| Step | In this project | Published design |
|---|---|---|
| Several systems, one database | Six source systems, each with its own codes; the data are translated, reconciled and stored once | Extract from different sources, consolidate, reconcile, store in one format [1], p. 5-2. Systems built at different times by different groups, each with its own meaning of the data [2], p. 17 |
| Detail is summarised | Sales by store, product and day instead of single receipts | Aggregation of sale items by product and date [1], p. 5-6 |
| Things that happen, and what they are compared by | Sales, returns, entries and invoices, compared by unit, product, account and day | Fact and dimension tables, for the example of sales [1], p. 5-7 to 5-10 |
| Budget beside actual | One row per unit, account and month with actual, budget and prior year | Fact tables with the same keys are combined, "e.g. budget and actual figures" [1], p. 5-10. Actual and budget by account and month [3], p. 352-353 |

## The tables

"Counterpart" means a table or module with the same kind of content, not the same fields. "Own" marks what is not in the sources, with the reason.

| Table | One row is | Counterpart |
|---|---|---|
| `unit` | a store, the webshop or the head office | [1] Location, figure 5, p. 5-4; [2] Store, table 2-8, p. 29-30 |
| `product` | a product | [1] Product, figure 5, p. 5-4; [2] Item, table 2-19, p. 34 |
| `account` | an account of the income statement | [3] accounts dimension, p. 352-353 |
| `calendar` | a day | [1] Period, figure 5, p. 5-4; [2] Date_dim, table 2-17, p. 33 |
| `holiday` | a public holiday | [2] Date_dim, field d_holiday, p. 33 |
| `sales_day` | a product sold in a store on a day | [2] Store_sales, table 2-1, p. 23-24, summarised as in [1], figure 10, p. 5-6 |
| `return_day` | a product returned to a store on a day | [2] Store_returns, table 2-2, p. 24-25 |
| `receipt_day` | the number of receipts of a store on a day | [2] s_purchase, table A-2, p. 100, counted |
| `trade_day` | a product group in a store on a day: sold, returned, cost | [1] aggregation, figure 10, p. 5-6 |
| `purchase_price` | a purchase price and the day from which it is valid | [2] Item, wholesale cost with start date, p. 34 |
| `delivery` | a delivery from a supplier | [4] inventory, movements, p. 10 |
| `stock_count` | a product group counted in a store in a month | [2] Inventory, table 2-7, p. 29 |
| `invoice` | an invoice of a supplier | [4] accounts payable, invoices, p. 10 |
| `ledger_entry` | an entry in the ledger | [4] general ledger, journals, p. 9 |
| `budget_line` | the budget of an account of a unit in a month | [3] scenario "Budget", p. 353 |
| `monthly` | actual, budget and prior year of an account of a unit in a month | [1] combined fact table, p. 5-10; [3] FinancialStatements, table 1, p. 352 |
| `hours_day` | the hours of a store on a day | own: explains staff cost by hours, overtime and agency work |
| `parcel_day` | the parcels of a unit with a carrier on a day | own: explains freight cost |
| `stock_out` | a product missing in a store from one day to another | own: explains lost sales |
| `opening_day` | the opening minutes of a store on a day | own: explains lost sales on days with shorter hours |
| `document` | a letter, note or contract | own: the evidence for a cause |
| `budget_workpaper` | quantity and rate behind a budget line | own: separates a quantity effect from a price effect |
| `budget_holiday` | a holiday with the date used in the budget | own: finds a holiday that the budget put in the wrong month |

Technical tables: `about`, `check_log`, `load_log`. They describe the build and are not counted.

## The source systems

Five of the six systems have a published counterpart, some of them only for a part of their tables: till [2], warehouse [2] and [4], ledger [4], invoices [4], budget [3]. The roster has none here. Which systems exist, and which table belongs to which system, is the project's own choice.

## What differs from the sources

- **No customers.** The sources keep customers. This project has none, because a variance by store and account does not need them and the data stay free of persons.
- **No single receipts.** The till delivers sums by product and day. That is enough to separate quantity from price.
- **No promotion table.** A promotion shows in the discounts and in the documents, and the agent has to find it there.
- **Actual and budget are columns,** as in [1]. In [3] they are two members of a scenario dimension.
- **Codes are the keys.** The sources of the retail tables use artificial keys. One company with two years of data does not need them.

## Sources

The first is the main source for the method, the others for the content of the tables. The second is an industry benchmark, not a model for building a system, as it says itself; the fourth is a guidance note for tax audits.

1. Moody, D. L., & Kortink, M. A. R. (2000). [*From Enterprise Models to Dimensional Models: A Methodology for Data Warehouse and Data Mart Design*](https://ceur-ws.org/Vol-28/paper5.pdf). DMDW 2000, Stockholm, p. 5-1 to 5-12.
2. Transaction Processing Performance Council. [*TPC Benchmark DS, Standard Specification, version 3.2.0*](https://www.tpc.org/tpc_documents_current_versions/pdf/tpc-ds_v3.2.0.pdf).
3. Lauría, E. J. M., & Greco, C. A. (2010). *OLAP for Financial Analysis and Planning: A Proof of Concept*. ICSOFT 2010, p. 347-355. [doi:10.5220/0003042603470355](https://doi.org/10.5220/0003042603470355).
4. OECD (2010). [*Guidance for the Standard Audit File - Tax, version 2.0*](https://web-archive-storage.oecd.org/aemint-web-archive-prod/web-archive/31/319f3ea18d49a9a849ac736cc1cb6b6325080f23fcee60705509cf6b00a8af4e.pdf).
