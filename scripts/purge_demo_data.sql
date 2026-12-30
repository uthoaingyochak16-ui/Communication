-- One-time, transaction-safe cleanup for records created by the retired
-- `app.demo_seed` utility. It never selects ordinary production records.
BEGIN;

UPDATE tasks
SET root_task_id = NULL
WHERE root_task_id IN (
  SELECT id FROM tasks WHERE manual_lead_data ->> 'source' = 'Demo'
);

DELETE FROM call_logs
WHERE task_id IN (
  SELECT id FROM tasks WHERE manual_lead_data ->> 'source' = 'Demo'
);

DELETE FROM customer_followups
WHERE customer_id IN (
  SELECT id FROM customers WHERE extra_data ->> '_demo' = '1'
);

DELETE FROM customer_groups
WHERE customer_id IN (
  SELECT id FROM customers WHERE extra_data ->> '_demo' = '1'
);

DELETE FROM tasks
WHERE manual_lead_data ->> 'source' = 'Demo';

DELETE FROM customers
WHERE extra_data ->> '_demo' = '1';

DELETE FROM daily_reports
WHERE extra_data ->> '_demo' = '1';

DELETE FROM payments
WHERE project_id IN (SELECT id FROM projects WHERE slug LIKE 'demo-sheet-%');

DELETE FROM registrations
WHERE project_id IN (SELECT id FROM projects WHERE slug LIKE 'demo-sheet-%');

DELETE FROM tasks
WHERE project_id IN (SELECT id FROM projects WHERE slug LIKE 'demo-sheet-%');

DELETE FROM form_fields
WHERE project_id IN (SELECT id FROM projects WHERE slug LIKE 'demo-sheet-%');

DELETE FROM projects
WHERE slug LIKE 'demo-sheet-%';

COMMIT;
