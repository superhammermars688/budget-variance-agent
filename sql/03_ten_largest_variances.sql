-- 03 The ten largest variances of one month, in euro. Change the month in the first line
WITH p AS (SELECT '2026-05' AS month)
SELECT u.unit_id, u.unit_name, a.label AS account, m.actual, m.budget, m.prior_year,
       m.actual - m.budget AS variance,
       ROUND(100.0 * (m.actual - m.budget) / NULLIF(m.budget, 0), 1) AS variance_pct
FROM monthly m
JOIN p         ON p.month = m.month
JOIN unit u    ON u.unit_id = m.unit_id
JOIN account a ON a.account = m.account
ORDER BY ABS(m.actual - m.budget) DESC
LIMIT 10;
