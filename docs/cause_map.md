# The cause map

The agent may explain a variance only with a cause from this map. If none fits, it says that the cause is unknown and a person takes over.

- **One layer.** A business cause points straight to the accounts it moves. "Fewer customers" is not in the map: it is what the figures show, not why it happened.
- **One cause, several accounts.** A larger promotion moves sales, cost of goods and staff cost. The agent reports it once.
- **Two kinds of evidence.** The proof names the cause. The support is a set of figures, from another system, that must fit it.
- **Set by hand.** Twelve months are too few to let an algorithm find the causes from the data.

Costs are positive amounts, so "higher" means more cost.

| No. | Cause | Effect against the budget | Proof | Support |
|---|---|---|---|---|
| C01 | Store closed or shorter hours | Net sales, cost of goods lower (stores) | Opening hours recorded by the tills | Hours worked |
| C02 | Works in front of the store | Net sales, cost of goods lower (stores) | Store note | Sales by product and day |
| C03 | A competitor opened nearby | Net sales, cost of goods lower (stores) | Store note | Sales by product and day |
| C04 | Products out of stock | Net sales, cost of goods lower | Stock and out-of-stock days | Sales by product and day |
| C05 | Price promotion larger, smaller or moved | Net sales, cost of goods, staff cost higher or lower | Promotion plan | Sales by product and day |
| C06 | Product mix changed | Net sales, cost of goods higher or lower | Sales by product and day | Budget workpaper |
| C07 | Season or holiday in another month than planned | Net sales, cost of goods, staff cost higher or lower | Holiday calendar of the budget | Sales of last year |
| C08 | More returns | Net sales, cost of goods lower; freight higher | Returns | Sales by product and day |
| C09 | Supplier price increase | Cost of goods higher | Supplier price letter | Goods received with purchase price |
| C10 | Damage or stock-count loss | Shrinkage higher | Stock count | Ledger entry, store note |
| C11 | Carrier price increase | Freight higher | Carrier price notice | Parcels shipped |
| C12 | Customers move from the stores to the webshop | Net sales, cost of goods lower (stores); net sales, cost of goods, freight higher (webshop) | Sales by channel | Parcels shipped |
| C13 | Overtime or more hours than planned | Staff cost higher | Hours worked | Ledger entry |
| C14 | General pay rise | Staff cost higher | Pay notice | Hours worked |
| C15 | Agency staff for absent employees | Staff cost higher | Absence record | Agency invoice |
| C16 | Advertising campaign added, cancelled or moved | Marketing higher or lower | Campaign plan | Ledger entry |
| C17 | Rent raised by the index clause | Rent higher | Lease contract | Ledger entry |
| C18 | Energy price change | Energy higher or lower | Energy contract | Ledger entry |
| C19 | Weather or faulty equipment | Energy higher or lower | Store note | Energy invoice with kWh, ledger entry |
| C20 | Booked in the wrong month * | Any account higher or lower | Invoice with service period | Ledger entry |
| C21 | Booked on the wrong account * | Any account higher or lower | Invoice with service period | Ledger entry |
| C22 | Error in the budget * | Any account higher or lower | Budget workpaper | Ledger of last year |

\* The books or the budget must be corrected, so a person always decides.

## Telling similar causes apart

| No. | Cause | Easily confused with | The check |
|---|---|---|---|
| C01 | Store closed or shorter hours | C02, C03 | Sales are missing on the closed days only. Employees are paid as usual, so staff cost does not fall. |
| C02 | Works in front of the store | C03, C04 | Fewer receipts in all product groups between two dates; sales come back when the works end. |
| C03 | A competitor opened nearby | C02, C05 | Fewer receipts from the opening date on, without a return in the following weeks. |
| C04 | Products out of stock | C02, C06 | Only the products without stock lose sales; the others are normal. |
| C05 | Price promotion larger, smaller or moved | C06, C07, C16 | The average price and the quantity change in opposite directions on the promotion days. |
| C06 | Product mix changed | C05, C09 | Prices per product are as planned; the shares of the product groups are not. |
| C07 | Season or holiday in another month than planned | C05 | The neighbouring month moves the other way, in all stores. |
| C08 | More returns | C06, C12 | Gross sales are as planned; credit notes are higher. |
| C09 | Supplier price increase | C06, C20 | The purchase price per piece rises from the date in the letter; quantities are normal. |
| C10 | Damage or stock-count loss | C21 | The counted quantity is below the book quantity. |
| C11 | Carrier price increase | C08, C12 | Cost per parcel rises; the number of parcels is as planned. |
| C12 | Customers move from the stores to the webshop | C03, C11 | Stores and webshop move in opposite directions; cost per parcel is as planned. |
| C13 | Overtime or more hours than planned | C05, C14, C15 | Hours are above plan; pay per hour is as planned apart from the overtime premium. |
| C14 | General pay rise | C13, C15 | Pay per hour rises in all stores from one date; hours are as planned. |
| C15 | Agency staff for absent employees | C13, C14 | One store only; absence in the roster and an invoice for the same weeks. |
| C16 | Advertising campaign added, cancelled or moved | C05, C20 | Advertising spend changes, not the selling prices. |
| C17 | Rent raised by the index clause | C20 | The same higher amount every month from the date in the lease. |
| C18 | Energy price change | C19 | The price per kWh changes; the kWh are as planned. |
| C19 | Weather or faulty equipment | C18 | The kWh change; the price per kWh is as planned. |
| C20 | Booked in the wrong month | C09, C16, C17 | The service period on the invoice is another month than the booking; the two months offset each other. |
| C21 | Booked on the wrong account | C10, C20 | Two accounts of the same store and month differ by the same amount, one up and one down. |
| C22 | Error in the budget | C06, C07 | The actual is in line with last year and the contracts; the budget line is not. |

This page is written by `bva cause-map` from `config/causes.yaml`.
