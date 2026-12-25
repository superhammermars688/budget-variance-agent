-- 05 One store by week: receipts, pieces, average price. Fewer receipts, or cheaper pieces?
WITH p AS (SELECT 'S07' AS unit_id, DATE '2026-03-30' AS first_day, DATE '2026-06-28' AS last_day),
sales AS (
    SELECT DATE_TRUNC('week', s.sale_date) AS week_start, SUM(s.pieces) AS pieces, SUM(s.paid_amount) AS paid
    FROM sales_day s JOIN p ON p.unit_id = s.unit_id AND s.sale_date BETWEEN p.first_day AND p.last_day
    GROUP BY DATE_TRUNC('week', s.sale_date)
), receipts AS (
    SELECT DATE_TRUNC('week', r.sale_date) AS week_start, SUM(r.receipts) AS receipts
    FROM receipt_day r JOIN p ON p.unit_id = r.unit_id AND r.sale_date BETWEEN p.first_day AND p.last_day
    GROUP BY DATE_TRUNC('week', r.sale_date)
)
SELECT s.week_start, r.receipts, s.pieces, s.paid AS gross_sales,
       ROUND(s.paid / s.pieces, 2)             AS price_per_piece,
       ROUND(1.0 * s.pieces / r.receipts, 2)   AS pieces_per_receipt
FROM sales s JOIN receipts r ON r.week_start = s.week_start
ORDER BY s.week_start;
