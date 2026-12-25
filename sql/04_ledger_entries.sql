-- 04 The ledger entries behind one figure, with the document of each entry
WITH p AS (SELECT 'S07' AS unit_id, '2026-05' AS month, 'other_unit_costs' AS account)
SELECT e.entry_no, e.posting_date, e.gl_label, e.amount, e.entry_text, e.doc_id, d.body AS document_text
FROM ledger_entry e
JOIN p ON p.unit_id = e.unit_id AND p.month = e.month AND p.account = e.account
LEFT JOIN document d ON d.doc_id = e.doc_id
ORDER BY e.posting_date, e.entry_no;
