-- 02 Do the ledger and the till show the same net sales? Every difference must be 0
WITH ledger AS (
    SELECT month, SUM(amount) AS ledger_sales
    FROM ledger_entry
    WHERE account = 'net_sales'
    GROUP BY month
), till AS (
    SELECT month, SUM(amount) AS till_sales
    FROM (
        SELECT SUBSTR(CAST(sale_date   AS VARCHAR), 1, 7) AS month,  paid_amount AS amount FROM sales_day
        UNION ALL
        SELECT SUBSTR(CAST(return_date AS VARCHAR), 1, 7) AS month, -paid_back   AS amount FROM return_day
    ) t
    GROUP BY month
)
SELECT l.month, l.ledger_sales, t.till_sales, l.ledger_sales - t.till_sales AS difference
FROM ledger l
JOIN till t ON t.month = l.month
ORDER BY l.month;
