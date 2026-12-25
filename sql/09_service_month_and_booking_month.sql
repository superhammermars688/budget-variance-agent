-- 09 Invoices booked in another month than the service. Limited to the first half of the year
SELECT i.doc_id, i.unit_id, i.vendor, i.description, i.amount,
       SUBSTR(CAST(i.service_from AS VARCHAR), 1, 7) AS service_month, e.month AS booking_month, e.gl_label
FROM invoice i
JOIN ledger_entry e ON e.doc_id = i.doc_id
WHERE SUBSTR(CAST(i.service_from AS VARCHAR), 1, 7) <> e.month
  AND i.service_from BETWEEN DATE '2026-01-01' AND DATE '2026-06-30'
ORDER BY i.service_from;
