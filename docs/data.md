# The data

Synthetic Home Retail (SHR) does not exist. An algorithm generates its figures and documents from the assumptions in [`config/world.yaml`](../config/world.yaml) and one seed. The same seed always gives the same company. No real company, person or document is in the data; senders are functions such as "Store manager". The names of suppliers and service firms are invented; if a real firm has the same name, that is chance.

## The company

| Unit | Number | Net sales a year, each | Sales area |
|---|---|---|---|
| Large store | 6 | EUR 3.40m | 2,000 m² |
| Medium store | 12 | EUR 1.65m | 1,000 m² |
| Small store | 6 | EUR 0.80m | 500 m² |
| Webshop | 1 | EUR 5.00m | none |

Together EUR 50m, without VAT, in one currency. There are 48 products in 8 groups and 10 accounts. The actual figures cover 2025 and 2026, the budget covers 2026.

## Compared with public statistics

Shares are per cent of net sales, taken from the budget of 2026.

| Measure | SHR | Public figure | Source |
|---|---|---|---|
| Gross margin after stock losses | 46.1% | EU 38.7%; nine countries 34.5% to 48.7% | [1] |
| Staff cost, stores and webshop | 17.1% | EU 16.0%; nine countries 10.7% to 20.6% | [1] |
| Operating result, before depreciation | 6.1% | EU 7.3%; nine countries 2.8% to 20.1% (gross operating rate) | [1] |
| Staff cost per hour | EUR 24.70 | EU EUR 24.83 in 2024 | [1] |
| Share of the webshop | 10% | Home-goods specialists 7.1%; all home goods 21.6% (Germany, 2025) | [2], p. 23 |
| Electricity a year | 74 kWh per m² | 74 kWh per m² in non-food stores (Germany) | [3], p. 16 |
| Heating a year | 66 kWh per m² | 66 kWh per m² in non-food stores (Germany) | [3], p. 16 |
| Price of electricity | EUR 0.200 per kWh | Euro area EUR 0.178 without taxes, EUR 0.218 with taxes but without VAT | [4] |
| Sales by month | 0.87 to 1.18 of the average | The same index: Germany, France and the Netherlands, 2024 and 2025 | [5] |

The nine countries are Austria, Belgium, Finland, France, Germany, Italy, the Netherlands, Portugal and Spain. The margin is above the EU average and close to Germany (45.1%) and Belgium (44.8%).

**Assumptions without a public source:** the size and number of the stores, rent (9.0%), marketing (2.4%), freight (2.0%), other store costs (2.8%), head office (5.5%), the discount effect of promotions, and the size of the normal variation.

## How a year is made

1. **A normal year.** Pieces sold by product, unit and day; from them hours, parcels, energy and invoices. The budget is this plan, the actual figures vary a little around it. Last year has this normal variation only.
2. **Hidden causes.** About 90 events are placed in 2026. Each one changes the records it would change in a real company: a street closure lowers the sales on certain days, a pay rise changes the hourly rate from a certain date. Easter really moves, from 20 April 2025 to 5 April 2026.
3. **The effect is measured, not estimated.** After each event the program recomputes the ledger. The effects add up: variance = normal variation + all events, to the cent.
4. **Documents.** Letters, notes, contracts and invoices from templates, among many that explain nothing. Some events have no document, in some the dates or amounts do not fit the figures, and some causes are not in the cause map. The agent has to notice this.

The answers are kept in a separate database that only the grading program opens. Six more companies with other seeds are used for the [test](evaluation.md).

## From six systems to one database

`bva data` writes the systems as a company would have them, each with its own codes, date format and signs. The first store is cost centre 3101 in the ledger, SHR-01 in the till and W-101 in the warehouse. Sales are negative in the ledger and positive in the budget.

`bva build` translates the codes with [`config/mapping.yaml`](../config/mapping.yaml) and runs 51 checks:

| Step | Check |
|---|---|
| 1 Codes | Every store, account and product code is known |
| 2 Duplicates | No record appears twice |
| 3 Completeness | Every unit has sales and a budget in every month |
| 4 Sales | Ledger = till, by unit and month |
| 5 Cost of goods | Ledger = pieces × purchase price; stock differences = stock counts |
| 6 Invoices | Each invoice is booked once with its amount; quantity × price = amount |
| 7 Totals | Entries = control totals of the ledger; budget lines = total of the budget file |
| 8 Loading | Rows loaded = rows in the source |

Which tables the database has, and which published designs they agree with, is in [database_design.md](database_design.md).

One cent of difference stops the build and leaves no database. An invoice in the wrong month or on the wrong account does not stop it: the amounts agree, and finding it is the agent's work.

The demonstration has about 1.1 million rows. Both commands together take a few seconds.

## What is examined

The limits are in [`config/policy.yaml`](../config/policy.yaml), the reasons in [decisions.md](decisions.md), D-012, D-013 and D-017. They were set on eight trial companies (seeds 1 to 8):

| | Store cases a year | Company-wide cases a year |
|---|---|---|
| Normal variation only | 0 to 4 variances in total | |
| With hidden causes | 93 to 124, about 9 a month | 11 or 12 |

About 90 causes are hidden in a year. Up to 3 of those that concern a single store stayed below the limits and led to no case.

## Limits

- The data and the cause map have the same author. A good result here does not show how the agent would do in a real company.
- The normal variation is small on purpose: 1.6% a month (one standard deviation) for the sales of a store. Real stores vary more, so real variances are harder to explain.
- Some single events are larger than in a real store, so that they pass the limits. In one case 493 pieces are missing at the stock count, about as many as the store sells in a month.
- All stores of one size have the same plan. Texts are short, clean and in English.
- No VAT, taxes, balance sheet or foreign currency.

## Sources

1. Eurostat, [`sbs_ovw_act`](https://ec.europa.eu/eurostat/databrowser/view/sbs_ovw_act/default/table), NACE G47.59, year 2024, update of 30 September 2026.
2. HDE (2026). [*Online-Monitor 2026*](https://einzelhandel.de/images/presse/Pressekonferenz/2026/onlinemonitor26/Online_Monitor_2026.pdf). Handelsverband Deutschland.
3. EHI Retail Institute (2025). [*Energiemanagement im Einzelhandel 2025*](https://www.ehi.org/wp-content/uploads/Downloads/Leseproben/EHI-Studie_Energiemanagement_2025_Leseprobe.pdf), public extract.
4. Eurostat, [`nrg_pc_205`](https://ec.europa.eu/eurostat/databrowser/view/nrg_pc_205/default/table), non-household users of 20 to 499 MWh, first half of 2026.
5. Eurostat, [`sts_trtu_m`](https://ec.europa.eu/eurostat/databrowser/view/sts_trtu_m/default/table), retail sale of non-food products except fuel, net turnover, not adjusted.
