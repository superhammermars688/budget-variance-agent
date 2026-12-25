-- 10 What do all stores have in common? The median variance of the 24 stores, by account
WITH p AS (SELECT '2026-05' AS month)
SELECT a.label AS account,
       ROUND(100 * MEDIAN((m.actual - m.budget) / m.budget), 2) AS median_pct,
       SUM(m.actual - m.budget)                                 AS all_stores_eur,
       ROUND(100 * SUM(m.actual - m.budget) / SUM(m.budget), 2) AS all_stores_pct
FROM monthly m
JOIN p         ON p.month = m.month
JOIN unit u    ON u.unit_id = m.unit_id AND u.kind = 'store'
JOIN account a ON a.account = m.account
WHERE m.budget <> 0
GROUP BY a.label, a.sort_order
ORDER BY a.sort_order;
