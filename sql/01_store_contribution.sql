-- 01 Store contribution of the year: actual, budget, last year
SELECT u.unit_id, u.unit_name, u.size,
       SUM(CASE WHEN a.type = 'revenue' THEN m.actual     ELSE -m.actual     END) AS actual,
       SUM(CASE WHEN a.type = 'revenue' THEN m.budget     ELSE -m.budget     END) AS budget,
       SUM(CASE WHEN a.type = 'revenue' THEN m.prior_year ELSE -m.prior_year END) AS last_year,
       SUM(CASE WHEN a.type = 'revenue' THEN m.actual - m.budget ELSE m.budget - m.actual END) AS better_or_worse
FROM monthly m
JOIN unit u    ON u.unit_id = m.unit_id
JOIN account a ON a.account = m.account
WHERE a.level = 'unit'
GROUP BY u.unit_id, u.unit_name, u.size
ORDER BY better_or_worse;
