-- MediPulse360 | STEP 34 | READ-ONLY HISTORICAL PREFLIGHT
-- Run the WHOLE file in pgAdmin Query Tool connected to medipulse360_db.
-- No data changes. All queries run in a read-only repeatable-read transaction.
-- IMPORTANT: This checks reserved H24-/H25- prefixes, NOT exact CSV-vs-DB IDs.
-- Exact collisions and final referential checks must also run during Step 35 staging.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

-- 01 Connection. Database must be medipulse360_db.
SELECT current_database() AS database_name, current_user AS connected_as,
       current_setting('transaction_read_only') AS read_only,
       current_setting('server_version') AS postgres_version;

-- 02 Required objects. Every status must be PRESENT.
WITH required(schema_name,object_name) AS (VALUES
 ('core','patients'),('core','doctors'),('core','departments'),
 ('core','doctor_departments'),('core','appointments'),('core','treatments'),
 ('core','billing'),('core','payment_transactions'),('core','patient_feedback'),
 ('core','doctor_schedules'),('audit','record_provenance'),('audit','etl_runs'),
 ('audit','data_quality_results'))
SELECT r.schema_name || '.' || r.object_name AS required_table,
       CASE WHEN to_regclass(format('%I.%I',r.schema_name,r.object_name)) IS NULL
            THEN 'FAIL: MISSING' ELSE 'PASS' END AS result
FROM required r ORDER BY required_table;

-- 03 Destination column inventory: compare against CSV headers before loading.
SELECT table_name, ordinal_position, column_name, data_type, is_nullable,
       character_maximum_length, column_default
FROM information_schema.columns
WHERE table_schema='core' AND table_name IN
 ('appointments','treatments','billing','payment_transactions',
  'patient_feedback','doctor_schedules')
ORDER BY table_name,ordinal_position;

-- 04 Expected CSV columns and compatible destination columns.
-- Missing columns => FAIL; review type and length in section 03.
WITH expected(t,c) AS (VALUES
 ('appointments','appointment_id'),('appointments','patient_id'),('appointments','doctor_id'),
 ('appointments','appointment_date'),('appointments','appointment_time'),
 ('appointments','reason_for_visit'),('appointments','status'),
 ('treatments','treatment_id'),('treatments','appointment_id'),
 ('treatments','treatment_type'),('treatments','description'),
 ('treatments','cost'),('treatments','treatment_date'),
 ('billing','bill_id'),('billing','patient_id'),('billing','treatment_id'),
 ('billing','bill_date'),('billing','amount'),('billing','payment_method'),('billing','payment_status'),
 ('payment_transactions','transaction_id'),('payment_transactions','bill_id'),
 ('payment_transactions','transaction_at'),('payment_transactions','transaction_amount'),
 ('payment_transactions','payment_method'),('payment_transactions','transaction_status'),
 ('payment_transactions','gateway_reference'),('payment_transactions','failure_reason'),
 ('payment_transactions','source_type'),
 ('patient_feedback','feedback_id'),('patient_feedback','appointment_id'),
 ('patient_feedback','patient_id'),('patient_feedback','rating'),
 ('patient_feedback','feedback_category'),('patient_feedback','comments'),
 ('patient_feedback','submitted_at'),('patient_feedback','source_type'),
 ('doctor_schedules','schedule_id'),('doctor_schedules','doctor_id'),
 ('doctor_schedules','department_id'),('doctor_schedules','schedule_date'),
 ('doctor_schedules','start_time'),('doctor_schedules','end_time'),
 ('doctor_schedules','slot_minutes'),('doctor_schedules','schedule_status'),
 ('doctor_schedules','source_type'))
SELECT e.t AS destination, e.c AS csv_column,
       CASE WHEN i.column_name IS NULL THEN 'FAIL: MISSING' ELSE 'PASS' END AS result
FROM expected e LEFT JOIN information_schema.columns i
 ON i.table_schema='core' AND i.table_name=e.t AND i.column_name=e.c
ORDER BY e.t,e.c;

-- 05 Constraints on destination tables. Review PK, FK, CHECK constraints.
SELECT c.conrelid::regclass AS table_name, c.conname AS constraint_name,
       CASE c.contype WHEN 'p' THEN 'PRIMARY KEY' WHEN 'f' THEN 'FOREIGN KEY'
         WHEN 'u' THEN 'UNIQUE' WHEN 'c' THEN 'CHECK' ELSE c.contype::text END AS type,
       pg_get_constraintdef(c.oid) AS definition
FROM pg_constraint c
WHERE c.conrelid IN ('core.appointments'::regclass,'core.treatments'::regclass,
 'core.billing'::regclass,'core.payment_transactions'::regclass,
 'core.patient_feedback'::regclass,'core.doctor_schedules'::regclass)
ORDER BY 1,3,2;

-- 06 Baseline counts. Keep output as pre-import snapshot.
SELECT 'core.patients' AS entity, COUNT(*) AS existing_rows FROM core.patients
UNION ALL SELECT 'core.doctors',COUNT(*) FROM core.doctors
UNION ALL SELECT 'core.departments',COUNT(*) FROM core.departments
UNION ALL SELECT 'core.doctor_departments',COUNT(*) FROM core.doctor_departments
UNION ALL SELECT 'core.appointments',COUNT(*) FROM core.appointments
UNION ALL SELECT 'core.treatments',COUNT(*) FROM core.treatments
UNION ALL SELECT 'core.billing',COUNT(*) FROM core.billing
UNION ALL SELECT 'core.payment_transactions',COUNT(*) FROM core.payment_transactions
UNION ALL SELECT 'core.patient_feedback',COUNT(*) FROM core.patient_feedback
UNION ALL SELECT 'core.doctor_schedules',COUNT(*) FROM core.doctor_schedules
UNION ALL SELECT 'audit.record_provenance',COUNT(*) FROM audit.record_provenance
ORDER BY entity;

-- 07 Existing appointments by year/status. 2024/2025 expected zero before backfill.
SELECT EXTRACT(YEAR FROM appointment_date)::int AS appointment_year,
       status,COUNT(*) AS appointments
FROM core.appointments GROUP BY 1,2 ORDER BY 1,2;

-- 08 Existing operational records in 2024/2025.
-- ALL rows must have zero; otherwise investigate before importing.
WITH existing AS (
 SELECT 'appointments' AS entity,COUNT(*) AS n FROM core.appointments
 WHERE appointment_date >= DATE '2024-01-01' AND appointment_date < DATE '2026-01-01'
 UNION ALL SELECT 'treatments',COUNT(*) FROM core.treatments
 WHERE treatment_date >= DATE '2024-01-01' AND treatment_date < DATE '2026-01-01'
 UNION ALL SELECT 'billing',COUNT(*) FROM core.billing
 WHERE bill_date >= DATE '2024-01-01' AND bill_date < DATE '2026-01-01'
 UNION ALL SELECT 'payment_transactions',COUNT(*) FROM core.payment_transactions
 WHERE transaction_at >= TIMESTAMPTZ '2024-01-01 00:00:00+05:30'
   AND transaction_at < TIMESTAMPTZ '2026-01-01 00:00:00+05:30'
 UNION ALL SELECT 'patient_feedback',COUNT(*) FROM core.patient_feedback
 WHERE submitted_at >= TIMESTAMPTZ '2024-01-01 00:00:00+05:30'
   AND submitted_at < TIMESTAMPTZ '2026-01-01 00:00:00+05:30'
 UNION ALL SELECT 'doctor_schedules',COUNT(*) FROM core.doctor_schedules
 WHERE schedule_date >= DATE '2024-01-01' AND schedule_date < DATE '2026-01-01'
)
SELECT entity,n AS existing_historical_rows,
       CASE WHEN n=0 THEN 'PASS' ELSE 'FAIL: HISTORICAL DATA EXISTS' END AS result
FROM existing ORDER BY entity;

-- 09 Reserved historical ID prefixes. ALL must be zero.
-- Conservative: any existing H24-/H25- identifier is a STOP, even if no exact collision.
WITH existing AS (
 SELECT 'appointments' AS entity,COUNT(*) AS n FROM core.appointments
 WHERE appointment_id LIKE 'H24-%' OR appointment_id LIKE 'H25-%'
 UNION ALL SELECT 'treatments',COUNT(*) FROM core.treatments
 WHERE treatment_id LIKE 'H24-%' OR treatment_id LIKE 'H25-%'
 UNION ALL SELECT 'billing',COUNT(*) FROM core.billing
 WHERE bill_id LIKE 'H24-%' OR bill_id LIKE 'H25-%'
 UNION ALL SELECT 'payment_transactions',COUNT(*) FROM core.payment_transactions
 WHERE transaction_id LIKE 'H24-%' OR transaction_id LIKE 'H25-%'
 UNION ALL SELECT 'patient_feedback',COUNT(*) FROM core.patient_feedback
 WHERE feedback_id LIKE 'H24-%' OR feedback_id LIKE 'H25-%'
 UNION ALL SELECT 'doctor_schedules',COUNT(*) FROM core.doctor_schedules
 WHERE schedule_id LIKE 'H24-%' OR schedule_id LIKE 'H25-%'
 UNION ALL SELECT 'audit.record_provenance',COUNT(*) FROM audit.record_provenance
 WHERE record_id LIKE 'H24-%' OR record_id LIKE 'H25-%'
)
SELECT entity,n AS reserved_id_count,
       CASE WHEN n=0 THEN 'PASS' ELSE 'FAIL: RESERVED ID ALREADY IN USE' END AS result
FROM existing ORDER BY entity;

-- 10 Master data readiness. Expected: 15,000 patients; 150 doctors; 12 departments;
-- 150 mappings. If counts differ, review master exports and generation inputs.
WITH master AS (
 SELECT 'patients' AS entity,COUNT(*) AS actual,15000::bigint AS expected FROM core.patients
 UNION ALL SELECT 'doctors',COUNT(*),150 FROM core.doctors
 UNION ALL SELECT 'departments',COUNT(*),12 FROM core.departments
 UNION ALL SELECT 'doctor_departments',COUNT(*),150 FROM core.doctor_departments
)
SELECT entity,actual,expected,
 CASE WHEN actual=expected THEN 'PASS' ELSE 'REVIEW: COUNT DIFFERS' END AS result
FROM master ORDER BY entity;

-- 11 Master referential integrity and doctor mapping cardinality.
SELECT 'doctors_without_mapping' AS check_name,COUNT(*) AS issues
FROM core.doctors d WHERE NOT EXISTS
 (SELECT 1 FROM core.doctor_departments dd WHERE dd.doctor_id=d.doctor_id)
UNION ALL
SELECT 'doctors_with_multiple_mappings',COUNT(*) FROM
 (SELECT doctor_id FROM core.doctor_departments GROUP BY doctor_id HAVING COUNT(*)<>1) x
UNION ALL
SELECT 'patients_without_registration_date',COUNT(*) FROM core.patients
WHERE registration_date IS NULL
UNION ALL
SELECT 'doctor_mappings_without_department',COUNT(*) FROM core.doctor_departments dd
LEFT JOIN core.departments dep ON dep.department_id=dd.department_id
WHERE dep.department_id IS NULL;

-- 12 Existing 2023/2026 preservation baseline (appointments, treatments, billing).
-- These counts must remain unchanged after historical import.
SELECT 'appointments' AS entity,EXTRACT(YEAR FROM appointment_date)::int AS year,COUNT(*) AS rows
FROM core.appointments WHERE appointment_date >= DATE '2023-01-01'
 AND (appointment_date < DATE '2024-01-01' OR
      (appointment_date >= DATE '2026-01-01' AND appointment_date < DATE '2027-01-01'))
GROUP BY 1,2
UNION ALL
SELECT 'treatments',EXTRACT(YEAR FROM treatment_date)::int,COUNT(*) FROM core.treatments
WHERE treatment_date >= DATE '2023-01-01'
 AND (treatment_date < DATE '2024-01-01' OR
      (treatment_date >= DATE '2026-01-01' AND treatment_date < DATE '2027-01-01'))
GROUP BY 1,2
UNION ALL
SELECT 'billing',EXTRACT(YEAR FROM bill_date)::int,COUNT(*) FROM core.billing
WHERE bill_date >= DATE '2023-01-01'
 AND (bill_date < DATE '2024-01-01' OR
      (bill_date >= DATE '2026-01-01' AND bill_date < DATE '2027-01-01'))
GROUP BY 1,2 ORDER BY entity,year;

-- 13 Source provenance registry: historical batch markers must not exist already.
SELECT generation_batch_id,entity_name,COUNT(*) AS records
FROM audit.record_provenance
WHERE record_id LIKE 'H24-%' OR record_id LIKE 'H25-%'
   OR generation_batch_id ILIKE '%historical%2024%'
   OR generation_batch_id ILIKE '%historical%2025%'
GROUP BY 1,2 ORDER BY 1,2;

-- 14 Check for existing date/doctor/time collisions in the 2024-2025 window.
SELECT doctor_id,appointment_date,appointment_time,COUNT(*) AS overlapping_rows
FROM core.appointments
WHERE appointment_date >= DATE '2024-01-01' AND appointment_date < DATE '2026-01-01'
GROUP BY 1,2,3 HAVING COUNT(*)>1 ORDER BY overlapping_rows DESC LIMIT 25;

-- END: closes read-only transaction. No changes are committed.
ROLLBACK;

-- GO / NO-GO: all required objects and CSV columns PASS; no existing historical
-- operational records; no H24/H25 prefix usage; master counts/relationships reviewed.
-- Keep baseline counts for comparison. Step 35 must check exact CSV IDs and FK
-- matches against live DB, use a single atomic transaction, and abort on errors.
