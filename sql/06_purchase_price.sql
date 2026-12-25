-- 06 Average purchase price per piece, by supplier and month
SELECT supplier, SUBSTR(CAST(delivery_date AS VARCHAR), 1, 7) AS month,
       SUM(pieces) AS pieces,
       ROUND(SUM(pieces * purchase_price) / SUM(pieces), 3) AS price_per_piece
FROM delivery
WHERE delivery_date >= DATE '2025-10-01'
GROUP BY supplier, SUBSTR(CAST(delivery_date AS VARCHAR), 1, 7)
ORDER BY supplier, month;
