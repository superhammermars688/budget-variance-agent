-- 07 Hours and staff cost of one store against the budget, by month
WITH p AS (SELECT 'S07' AS unit_id),
hours AS (
    SELECT SUBSTR(CAST(h.work_date AS VARCHAR), 1, 7) AS month,
           SUM(h.paid_hours) AS paid, SUM(h.overtime_hours) AS overtime, SUM(h.agency_hours) AS agency, SUM(h.absence_hours) AS absence
    FROM hours_day h JOIN p ON p.unit_id = h.unit_id
    GROUP BY SUBSTR(CAST(h.work_date AS VARCHAR), 1, 7)
), plan AS (
    SELECT w.month, SUM(w.quantity) AS planned_hours
    FROM budget_workpaper w JOIN p ON p.unit_id = w.unit_id
    WHERE w.account = 'staff'
    GROUP BY w.month
)
SELECT m.month, pl.planned_hours, h.paid, h.overtime, h.agency, h.absence,
       m.budget AS budget_eur, m.actual AS actual_eur,
       ROUND(m.actual / (h.paid + h.overtime + h.agency), 2) AS cost_per_hour
FROM monthly m
JOIN p       ON p.unit_id = m.unit_id
JOIN hours h ON h.month = m.month
JOIN plan pl ON pl.month = m.month
WHERE m.account = 'staff'
ORDER BY m.month;
