-- 08 Days without stock in one month, by unit and product group
WITH p AS (SELECT DATE '2026-05-01' AS first_day, DATE '2026-05-31' AS last_day)
SELECT s.unit_id, u.unit_name, r.product_group,
       COUNT(DISTINCT s.article) AS articles,
       SUM(DATE_DIFF('day', GREATEST(s.first_day, p.first_day), LEAST(s.last_day, p.last_day)) + 1) AS article_days
FROM stock_out s
JOIN p         ON s.first_day <= p.last_day AND s.last_day >= p.first_day
JOIN unit u    ON u.unit_id = s.unit_id
JOIN product r ON r.article = s.article
GROUP BY s.unit_id, u.unit_name, r.product_group
ORDER BY article_days DESC, s.unit_id;
