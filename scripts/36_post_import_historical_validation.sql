-- MediPulse360 | Step 36 | INDEPENDENT POST-IMPORT VALIDATION
-- PostgreSQL 18; run entire file using psql -v ON_ERROR_STOP=1 -f ... -o ...
-- READ ONLY. Expected batch: HIST-2024-2025-BACKFILL-V1; audit run ID 5.
-- A PASS indicates the particular SQL assertion passed, not a guarantee of unchanged row content.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

-- 01: Connection
SELECT current_database() AS database_name, current_user AS connected_as,
       current_setting('transaction_read_only') AS read_only,
       current_setting('server_version') AS server_version;

-- 02: Total core counts: ALL must PASS
WITH expected(entity,expected_rows) AS (VALUES
 ('appointments',120000::bigint),('treatments',84000),('billing',84000),
 ('payment_transactions',83800),('patient_feedback',52092),('doctor_schedules',81113),
 ('patients',15000),('doctors',150),('departments',12),('doctor_departments',150)),
 actual(entity,actual_rows) AS (
 SELECT 'appointments',count(*) FROM core.appointments UNION ALL
 SELECT 'treatments',count(*) FROM core.treatments UNION ALL
 SELECT 'billing',count(*) FROM core.billing UNION ALL
 SELECT 'payment_transactions',count(*) FROM core.payment_transactions UNION ALL
 SELECT 'patient_feedback',count(*) FROM core.patient_feedback UNION ALL
 SELECT 'doctor_schedules',count(*) FROM core.doctor_schedules UNION ALL
 SELECT 'patients',count(*) FROM core.patients UNION ALL
 SELECT 'doctors',count(*) FROM core.doctors UNION ALL
 SELECT 'departments',count(*) FROM core.departments UNION ALL
 SELECT 'doctor_departments',count(*) FROM core.doctor_departments)
SELECT e.entity,e.expected_rows,a.actual_rows,
 CASE WHEN e.expected_rows=a.actual_rows THEN 'PASS' ELSE 'FAIL' END AS result
FROM expected e JOIN actual a USING(entity) ORDER BY e.entity;

-- 03: Historical row counts by year: ALL must PASS
WITH expected(entity,yr,expected_rows) AS (VALUES
 ('appointments',2024,30000::bigint),('appointments',2025,40000),
 ('treatments',2024,21000),('treatments',2025,28000),
 ('billing',2024,21000),('billing',2025,28000),
 ('payment_transactions',2024,21000),('payment_transactions',2025,28000),
 ('patient_feedback',2024,13043),('patient_feedback',2025,17395),
 ('doctor_schedules',2024,23222),('doctor_schedules',2025,28434)),
 actual(entity,yr,actual_rows) AS (
 SELECT 'appointments',EXTRACT(YEAR FROM appointment_date)::int,count(*) FROM core.appointments WHERE appointment_date >= DATE '2024-01-01' AND appointment_date < DATE '2026-01-01' GROUP BY 2 UNION ALL
 SELECT 'treatments',EXTRACT(YEAR FROM treatment_date)::int,count(*) FROM core.treatments WHERE treatment_date >= DATE '2024-01-01' AND treatment_date < DATE '2026-01-01' GROUP BY 2 UNION ALL
 SELECT 'billing',EXTRACT(YEAR FROM bill_date)::int,count(*) FROM core.billing WHERE bill_date >= DATE '2024-01-01' AND bill_date < DATE '2026-01-01' GROUP BY 2 UNION ALL
 SELECT 'payment_transactions',EXTRACT(YEAR FROM transaction_at AT TIME ZONE 'Asia/Kolkata')::int,count(*) FROM core.payment_transactions WHERE (transaction_at AT TIME ZONE 'Asia/Kolkata')::date >= DATE '2024-01-01' AND (transaction_at AT TIME ZONE 'Asia/Kolkata')::date < DATE '2026-01-01' GROUP BY 2 UNION ALL
 SELECT 'patient_feedback',EXTRACT(YEAR FROM submitted_at AT TIME ZONE 'Asia/Kolkata')::int,count(*) FROM core.patient_feedback WHERE (submitted_at AT TIME ZONE 'Asia/Kolkata')::date >= DATE '2024-01-01' AND (submitted_at AT TIME ZONE 'Asia/Kolkata')::date < DATE '2026-01-01' GROUP BY 2 UNION ALL
 SELECT 'doctor_schedules',EXTRACT(YEAR FROM schedule_date)::int,count(*) FROM core.doctor_schedules WHERE schedule_date >= DATE '2024-01-01' AND schedule_date < DATE '2026-01-01' GROUP BY 2)
SELECT e.entity,e.yr,e.expected_rows,coalesce(a.actual_rows,0) AS actual_rows,
 CASE WHEN e.expected_rows=coalesce(a.actual_rows,0) THEN 'PASS' ELSE 'FAIL' END AS result
FROM expected e LEFT JOIN actual a USING(entity,yr) ORDER BY e.entity,e.yr;

-- 04: Appointment status exact targets
WITH expected(yr,status,expected_rows) AS (VALUES
 (2024,'Completed',21000::bigint),(2024,'Cancelled',5100),(2024,'No-show',3900),
 (2025,'Completed',28000),(2025,'Cancelled',6800),(2025,'No-show',5200)),
 actual AS (SELECT EXTRACT(YEAR FROM appointment_date)::int AS yr,status,count(*) AS actual_rows
 FROM core.appointments WHERE appointment_date >= DATE '2024-01-01' AND appointment_date < DATE '2026-01-01' GROUP BY 1,2)
SELECT coalesce(e.yr,a.yr) AS yr,coalesce(e.status,a.status) AS status,
 coalesce(e.expected_rows,0) AS expected_rows,coalesce(a.actual_rows,0) AS actual_rows,
 CASE WHEN e.expected_rows IS NOT NULL AND e.expected_rows=a.actual_rows THEN 'PASS' ELSE 'FAIL' END AS result
FROM expected e FULL JOIN actual a USING(yr,status) ORDER BY 1,2;

-- 05: Protected year counts (baseline from Step 34). ALL must PASS.
-- Counts alone cannot prove original record values have not changed.
WITH expected(entity,yr,expected_rows) AS (VALUES
 ('appointments',2023,200::bigint),('appointments',2026,49800),
 ('treatments',2023,200),('treatments',2026,34800),
 ('billing',2023,200),('billing',2026,34800)),
 actual(entity,yr,actual_rows) AS (
 SELECT 'appointments',EXTRACT(YEAR FROM appointment_date)::int,count(*) FROM core.appointments WHERE EXTRACT(YEAR FROM appointment_date)::int IN (2023,2026) GROUP BY 2 UNION ALL
 SELECT 'treatments',EXTRACT(YEAR FROM treatment_date)::int,count(*) FROM core.treatments WHERE EXTRACT(YEAR FROM treatment_date)::int IN (2023,2026) GROUP BY 2 UNION ALL
 SELECT 'billing',EXTRACT(YEAR FROM bill_date)::int,count(*) FROM core.billing WHERE EXTRACT(YEAR FROM bill_date)::int IN (2023,2026) GROUP BY 2)
SELECT e.entity,e.yr,e.expected_rows,coalesce(a.actual_rows,0) AS actual_rows,
 CASE WHEN e.expected_rows=coalesce(a.actual_rows,0) THEN 'PASS' ELSE 'FAIL' END AS result
FROM expected e LEFT JOIN actual a USING(entity,yr) ORDER BY 1,2;

-- 06: Batch audit run (expected run_id 5)
SELECT run_id,pipeline_name,batch_id,run_status,rows_read,rows_inserted,rows_rejected,
 started_at,finished_at,
 CASE WHEN run_id=5 AND batch_id='HIST-2024-2025-BACKFILL-V1'
 AND run_status='Succeeded' AND rows_read=299094 AND rows_inserted=299094
 AND rows_rejected=0 AND finished_at IS NOT NULL THEN 'PASS' ELSE 'FAIL' END AS result
FROM audit.etl_runs WHERE run_id=5 OR batch_id='HIST-2024-2025-BACKFILL-V1'
ORDER BY run_id;

-- 07: Provenance per entity, source year and source type
WITH expected(entity,yr,n) AS (VALUES
 ('appointments',2024,30000::bigint),('appointments',2025,40000),
 ('treatments',2024,21000),('treatments',2025,28000),
 ('billing',2024,21000),('billing',2025,28000),
 ('payment_transactions',2024,21000),('payment_transactions',2025,28000),
 ('patient_feedback',2024,13043),('patient_feedback',2025,17395),
 ('doctor_schedules',2024,23222),('doctor_schedules',2025,28434)),
 actual AS (SELECT entity_name AS entity,
 CASE WHEN record_id LIKE 'H24-%' THEN 2024 WHEN record_id LIKE 'H25-%' THEN 2025 ELSE NULL END AS yr,
 count(*) AS n,count(*) FILTER (WHERE source_type <> 'Synthetic' OR source_dataset IS DISTINCT FROM
 CASE WHEN record_id LIKE 'H24-%' THEN 'historical_2024/'||entity_name||'.csv' ELSE 'historical_2025/'||entity_name||'.csv' END) AS bad_metadata
 FROM audit.record_provenance WHERE generation_batch_id='HIST-2024-2025-BACKFILL-V1' GROUP BY 1,2)
SELECT coalesce(e.entity,a.entity) AS entity,coalesce(e.yr,a.yr) AS yr,
 coalesce(e.n,0) AS expected_rows,coalesce(a.n,0) AS actual_rows,coalesce(a.bad_metadata,0) AS bad_metadata,
 CASE WHEN e.n IS NOT NULL AND e.n=a.n AND a.bad_metadata=0 THEN 'PASS' ELSE 'FAIL' END AS result
FROM expected e FULL JOIN actual a USING(entity,yr) ORDER BY 1,2;
SELECT count(*) AS batch_provenance_rows,
 CASE WHEN count(*)=299094 THEN 'PASS' ELSE 'FAIL' END AS result
FROM audit.record_provenance WHERE generation_batch_id='HIST-2024-2025-BACKFILL-V1';

-- 08: Provenance rows must correspond to real core IDs (all issue counts = 0)
WITH p AS (SELECT entity_name,record_id FROM audit.record_provenance WHERE generation_batch_id='HIST-2024-2025-BACKFILL-V1'),
 issues AS (
 SELECT 'appointments' AS check_name,count(*) AS issues FROM p LEFT JOIN core.appointments a ON a.appointment_id=p.record_id WHERE p.entity_name='appointments' AND a.appointment_id IS NULL UNION ALL
 SELECT 'treatments',count(*) FROM p LEFT JOIN core.treatments t ON t.treatment_id=p.record_id WHERE p.entity_name='treatments' AND t.treatment_id IS NULL UNION ALL
 SELECT 'billing',count(*) FROM p LEFT JOIN core.billing b ON b.bill_id=p.record_id WHERE p.entity_name='billing' AND b.bill_id IS NULL UNION ALL
 SELECT 'payment_transactions',count(*) FROM p LEFT JOIN core.payment_transactions t ON t.transaction_id=p.record_id WHERE p.entity_name='payment_transactions' AND t.transaction_id IS NULL UNION ALL
 SELECT 'patient_feedback',count(*) FROM p LEFT JOIN core.patient_feedback f ON f.feedback_id=p.record_id WHERE p.entity_name='patient_feedback' AND f.feedback_id IS NULL UNION ALL
 SELECT 'doctor_schedules',count(*) FROM p LEFT JOIN core.doctor_schedules s ON s.schedule_id=p.record_id WHERE p.entity_name='doctor_schedules' AND s.schedule_id IS NULL)
SELECT check_name,issues,CASE WHEN issues=0 THEN 'PASS' ELSE 'FAIL' END AS result FROM issues ORDER BY check_name;

-- 09: Relational and business integrity, historical records only. All issue counts must be zero.
WITH a AS (SELECT * FROM core.appointments WHERE appointment_date >= DATE '2024-01-01' AND appointment_date < DATE '2026-01-01'),
 t AS (SELECT t.* FROM core.treatments t JOIN a USING(appointment_id)),
 b AS (SELECT b.* FROM core.billing b JOIN t USING(treatment_id)),
 tx AS (SELECT x.* FROM core.payment_transactions x JOIN b USING(bill_id)),
 f AS (SELECT f.* FROM core.patient_feedback f JOIN a USING(appointment_id)),
 s AS (SELECT * FROM core.doctor_schedules WHERE schedule_date >= DATE '2024-01-01' AND schedule_date < DATE '2026-01-01'),
 issues AS (
 SELECT 'invalid appointment status' AS check_name,count(*) AS n FROM a WHERE status IS NULL OR status NOT IN ('Completed','Cancelled','No-show') UNION ALL
 SELECT 'appointment before patient registration',count(*) FROM a JOIN core.patients p USING(patient_id) WHERE a.appointment_date<p.registration_date UNION ALL
 SELECT 'missing patient or doctor',count(*) FROM a LEFT JOIN core.patients p USING(patient_id) LEFT JOIN core.doctors d USING(doctor_id) WHERE p.patient_id IS NULL OR d.doctor_id IS NULL UNION ALL
 SELECT 'doctor/date/time appointment collisions',count(*) FROM (SELECT doctor_id,appointment_date,appointment_time FROM a GROUP BY 1,2,3 HAVING count(*)>1) x UNION ALL
 SELECT 'appointments outside available schedule',count(*) FROM a WHERE NOT EXISTS (SELECT 1 FROM s WHERE s.doctor_id=a.doctor_id AND s.schedule_date=a.appointment_date AND s.schedule_status='Available' AND a.appointment_time>=s.start_time AND a.appointment_time<s.end_time) UNION ALL
 SELECT 'duplicate schedule doctor/date',count(*) FROM (SELECT doctor_id,schedule_date FROM s GROUP BY 1,2 HAVING count(*)>1) x UNION ALL
 SELECT 'invalid schedule fields or mapping',count(*) FROM s LEFT JOIN core.doctor_departments m ON m.doctor_id=s.doctor_id AND m.department_id=s.department_id WHERE m.doctor_id IS NULL OR s.schedule_status<>'Available' OR s.source_type<>'Synthetic' OR s.end_time<=s.start_time UNION ALL
 SELECT 'treatment not completed/same-day',count(*) FROM t JOIN a USING(appointment_id) WHERE a.status<>'Completed' OR t.treatment_date IS DISTINCT FROM a.appointment_date UNION ALL
 SELECT 'completed appointments without exactly one treatment',count(*) FROM a WHERE a.status='Completed' AND (SELECT count(*) FROM t WHERE t.appointment_id=a.appointment_id)<>1 UNION ALL
 SELECT 'billing patient/date/amount mismatch',count(*) FROM b JOIN t USING(treatment_id) JOIN a USING(appointment_id) WHERE b.patient_id<>a.patient_id OR b.bill_date IS DISTINCT FROM a.appointment_date OR b.amount IS NULL OR b.amount<0 OR b.payment_status NOT IN ('Paid','Failed') UNION ALL
 SELECT 'treatment without exactly one bill',count(*) FROM t LEFT JOIN b USING(treatment_id) WHERE b.bill_id IS NULL UNION ALL
 SELECT 'bill with duplicate transactions',count(*) FROM (SELECT bill_id FROM tx GROUP BY bill_id HAVING count(*)>1) x UNION ALL
 SELECT 'bill without transaction',count(*) FROM b LEFT JOIN tx USING(bill_id) WHERE tx.transaction_id IS NULL UNION ALL
 SELECT 'transaction status/amount/date mismatch',count(*) FROM tx JOIN b USING(bill_id) WHERE (b.payment_status='Paid' AND tx.transaction_status<>'Successful') OR (b.payment_status='Failed' AND tx.transaction_status<>'Failed') OR tx.transaction_amount IS DISTINCT FROM b.amount OR (tx.transaction_at AT TIME ZONE 'Asia/Kolkata')::date IS DISTINCT FROM b.bill_date OR tx.source_type<>'Synthetic' UNION ALL
 SELECT 'feedback patient/status/date/rating mismatch',count(*) FROM f JOIN a USING(appointment_id) WHERE f.patient_id<>a.patient_id OR a.status<>'Completed' OR (f.submitted_at AT TIME ZONE 'Asia/Kolkata')::date IS DISTINCT FROM a.appointment_date OR f.rating NOT BETWEEN 1 AND 5 OR f.source_type<>'Synthetic' UNION ALL
 SELECT 'duplicate feedback per appointment',count(*) FROM (SELECT appointment_id FROM f GROUP BY 1 HAVING count(*)>1) x
)
SELECT check_name,n AS issues,CASE WHEN n=0 THEN 'PASS' ELSE 'FAIL' END AS result FROM issues ORDER BY check_name;

-- 10: Financial reconciliation by year; collected revenue = Paid/Successful only.
WITH x AS (
 SELECT EXTRACT(YEAR FROM b.bill_date)::int AS yr,b.bill_id,b.amount,b.payment_status,
 tx.transaction_id,tx.transaction_status,tx.transaction_amount
 FROM core.billing b LEFT JOIN core.payment_transactions tx USING(bill_id)
 WHERE b.bill_date >= DATE '2024-01-01' AND b.bill_date < DATE '2026-01-01')
SELECT yr,count(DISTINCT bill_id) AS bills,
 count(*) FILTER (WHERE payment_status='Paid') AS paid_bills,
 count(*) FILTER (WHERE payment_status='Failed') AS failed_bills,
 count(*) FILTER (WHERE payment_status='Pending') AS pending_bills,
 count(*) FILTER (WHERE transaction_status='Successful') AS successful_transactions,
 count(*) FILTER (WHERE transaction_status='Failed') AS failed_transactions,
 count(*) FILTER (WHERE transaction_status='Pending') AS pending_transactions,
 sum(amount) FILTER (WHERE payment_status='Paid') AS paid_bill_amount,
 sum(transaction_amount) FILTER (WHERE transaction_status='Successful') AS collected_transaction_amount,
 sum(amount) FILTER (WHERE payment_status='Failed') AS failed_bill_amount
FROM x GROUP BY yr ORDER BY yr;

-- 11: Every historical-prefix row must have matching batch provenance. All issues = 0.
WITH issues AS (
 SELECT 'appointments missing batch provenance' AS check_name,count(*) AS issues FROM core.appointments t LEFT JOIN audit.record_provenance p ON p.entity_name='appointments' AND p.record_id=t.appointment_id AND p.generation_batch_id='HIST-2024-2025-BACKFILL-V1' WHERE (t.appointment_id LIKE 'H24-%' OR t.appointment_id LIKE 'H25-%') AND p.record_id IS NULL UNION ALL
 SELECT 'treatments missing batch provenance' AS check_name,count(*) AS issues FROM core.treatments t LEFT JOIN audit.record_provenance p ON p.entity_name='treatments' AND p.record_id=t.treatment_id AND p.generation_batch_id='HIST-2024-2025-BACKFILL-V1' WHERE (t.treatment_id LIKE 'H24-%' OR t.treatment_id LIKE 'H25-%') AND p.record_id IS NULL UNION ALL
 SELECT 'billing missing batch provenance' AS check_name,count(*) AS issues FROM core.billing t LEFT JOIN audit.record_provenance p ON p.entity_name='billing' AND p.record_id=t.bill_id AND p.generation_batch_id='HIST-2024-2025-BACKFILL-V1' WHERE (t.bill_id LIKE 'H24-%' OR t.bill_id LIKE 'H25-%') AND p.record_id IS NULL UNION ALL
 SELECT 'payment_transactions missing batch provenance' AS check_name,count(*) AS issues FROM core.payment_transactions t LEFT JOIN audit.record_provenance p ON p.entity_name='payment_transactions' AND p.record_id=t.transaction_id AND p.generation_batch_id='HIST-2024-2025-BACKFILL-V1' WHERE (t.transaction_id LIKE 'H24-%' OR t.transaction_id LIKE 'H25-%') AND p.record_id IS NULL UNION ALL
 SELECT 'patient_feedback missing batch provenance' AS check_name,count(*) AS issues FROM core.patient_feedback t LEFT JOIN audit.record_provenance p ON p.entity_name='patient_feedback' AND p.record_id=t.feedback_id AND p.generation_batch_id='HIST-2024-2025-BACKFILL-V1' WHERE (t.feedback_id LIKE 'H24-%' OR t.feedback_id LIKE 'H25-%') AND p.record_id IS NULL UNION ALL
 SELECT 'doctor_schedules missing batch provenance' AS check_name,count(*) AS issues FROM core.doctor_schedules t LEFT JOIN audit.record_provenance p ON p.entity_name='doctor_schedules' AND p.record_id=t.schedule_id AND p.generation_batch_id='HIST-2024-2025-BACKFILL-V1' WHERE (t.schedule_id LIKE 'H24-%' OR t.schedule_id LIKE 'H25-%') AND p.record_id IS NULL
) SELECT check_name,issues,CASE WHEN issues=0 THEN 'PASS' ELSE 'FAIL' END AS result FROM issues ORDER BY check_name;

ROLLBACK;
