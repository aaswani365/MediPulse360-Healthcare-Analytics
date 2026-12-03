-- ============================================================================
-- MediPulse 360 | 14_Pre_Import_PostgreSQL_Validation.sql
-- Purpose: READ-ONLY PostgreSQL pre-import inspection.
-- Run in pgAdmin Query Tool, connected to medipulse360_db.
-- Does NOT load, delete, update, truncate, or create any data.
-- Review all results before proceeding to synthetic CSV import.
-- ============================================================================

-- 01 | Connection and schema availability
SELECT current_database() AS connected_database,
       current_user AS connected_user,
       current_setting('server_version') AS postgresql_version;

SELECT s.schema_name,
       CASE WHEN s.schema_name IN (SELECT schema_name FROM information_schema.schemata)
            THEN 'PRESENT' ELSE 'MISSING' END AS status
FROM (VALUES ('raw'), ('staging'), ('core'), ('analytics'), ('audit')) AS s(schema_name)
ORDER BY s.schema_name;

-- 02 | Required destination and audit tables (10 core + provenance)
WITH required(schema_name, table_name) AS (
    VALUES ('core','patients'), ('core','doctors'), ('core','appointments'),
           ('core','treatments'), ('core','billing'), ('core','departments'),
           ('core','doctor_departments'), ('core','doctor_schedules'),
           ('core','payment_transactions'), ('core','patient_feedback'),
           ('audit','record_provenance'), ('audit','etl_runs'),
           ('audit','data_quality_results')
)
SELECT r.schema_name, r.table_name,
       CASE WHEN t.table_name IS NOT NULL THEN 'PRESENT' ELSE 'MISSING' END AS status
FROM required r
LEFT JOIN information_schema.tables t
  ON t.table_schema = r.schema_name AND t.table_name = r.table_name
ORDER BY r.schema_name, r.table_name;

-- 03 | Current row counts. Expected before import: original core 50/10/200/200/200,
--      departments 12, mappings 10, schedules/payments/feedback 0.
SELECT 'core.patients' AS entity, count(*) AS rows FROM core.patients
UNION ALL SELECT 'core.doctors', count(*) FROM core.doctors
UNION ALL SELECT 'core.appointments', count(*) FROM core.appointments
UNION ALL SELECT 'core.treatments', count(*) FROM core.treatments
UNION ALL SELECT 'core.billing', count(*) FROM core.billing
UNION ALL SELECT 'core.departments', count(*) FROM core.departments
UNION ALL SELECT 'core.doctor_departments', count(*) FROM core.doctor_departments
UNION ALL SELECT 'core.doctor_schedules', count(*) FROM core.doctor_schedules
UNION ALL SELECT 'core.payment_transactions', count(*) FROM core.payment_transactions
UNION ALL SELECT 'core.patient_feedback', count(*) FROM core.patient_feedback
UNION ALL SELECT 'audit.record_provenance', count(*) FROM audit.record_provenance
ORDER BY entity;

-- 04 | Check original-record preservation by provenance.
--      Expected: 50 patients, 10 doctors, 200 appointments, 200 treatments, 200 billing.
SELECT entity_name, source_type, count(*) AS records
FROM audit.record_provenance
GROUP BY entity_name, source_type
ORDER BY entity_name, source_type;

-- 05 | Expected baseline counts and differences. Any nonzero difference needs review.
WITH expected(entity, expected_rows) AS (
    VALUES ('patients',50), ('doctors',10), ('appointments',200),
           ('treatments',200), ('billing',200), ('departments',12),
           ('doctor_departments',10), ('doctor_schedules',0),
           ('payment_transactions',0), ('patient_feedback',0)
), actual(entity, actual_rows) AS (
    SELECT 'patients',count(*) FROM core.patients
    UNION ALL SELECT 'doctors',count(*) FROM core.doctors
    UNION ALL SELECT 'appointments',count(*) FROM core.appointments
    UNION ALL SELECT 'treatments',count(*) FROM core.treatments
    UNION ALL SELECT 'billing',count(*) FROM core.billing
    UNION ALL SELECT 'departments',count(*) FROM core.departments
    UNION ALL SELECT 'doctor_departments',count(*) FROM core.doctor_departments
    UNION ALL SELECT 'doctor_schedules',count(*) FROM core.doctor_schedules
    UNION ALL SELECT 'payment_transactions',count(*) FROM core.payment_transactions
    UNION ALL SELECT 'patient_feedback',count(*) FROM core.patient_feedback
)
SELECT e.entity, e.expected_rows, a.actual_rows,
       a.actual_rows - e.expected_rows AS difference,
       CASE WHEN a.actual_rows = e.expected_rows THEN 'PASS' ELSE 'REVIEW' END AS status
FROM expected e JOIN actual a USING (entity)
ORDER BY e.entity;

-- 06 | Synthetic-prefix rows already present in destination tables.
--      Synthetic generator IDs: SP*, SD*, SA*, ST*, SB*.
--      Nonzero counts may indicate partial imports; do NOT automatically delete.
SELECT 'patients SP' AS check_name, count(*) AS existing_rows
FROM core.patients WHERE patient_id LIKE 'SP%'
UNION ALL SELECT 'doctors SD', count(*) FROM core.doctors WHERE doctor_id LIKE 'SD%'
UNION ALL SELECT 'appointments SA', count(*) FROM core.appointments WHERE appointment_id LIKE 'SA%'
UNION ALL SELECT 'treatments ST', count(*) FROM core.treatments WHERE treatment_id LIKE 'ST%'
UNION ALL SELECT 'billing SB', count(*) FROM core.billing WHERE bill_id LIKE 'SB%'
UNION ALL SELECT 'schedules any', count(*) FROM core.doctor_schedules
UNION ALL SELECT 'transactions any', count(*) FROM core.payment_transactions
UNION ALL SELECT 'feedback any', count(*) FROM core.patient_feedback
ORDER BY check_name;

-- 07 | Existing primary-key and foreign-key constraints in core.
SELECT tc.table_name, tc.constraint_type, tc.constraint_name,
       string_agg(kcu.column_name, ', ' ORDER BY kcu.ordinal_position) AS columns
FROM information_schema.table_constraints tc
LEFT JOIN information_schema.key_column_usage kcu
  ON tc.constraint_catalog = kcu.constraint_catalog
 AND tc.constraint_schema = kcu.constraint_schema
 AND tc.constraint_name = kcu.constraint_name
 AND tc.table_name = kcu.table_name
WHERE tc.table_schema = 'core'
  AND tc.constraint_type IN ('PRIMARY KEY', 'FOREIGN KEY')
GROUP BY tc.table_name, tc.constraint_type, tc.constraint_name
ORDER BY tc.table_name, tc.constraint_type, tc.constraint_name;

-- 08 | Inspect target column types, nullability, and lengths for CSV compatibility.
SELECT table_name, ordinal_position, column_name, data_type,
       character_maximum_length, numeric_precision, numeric_scale,
       is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = 'core'
  AND table_name IN ('patients','doctors','appointments','treatments','billing',
                     'doctor_schedules','payment_transactions','patient_feedback')
ORDER BY table_name, ordinal_position;

-- 09 | Confirm doctor-to-department master data.
SELECT d.department_id, d.department_name,
       count(dd.doctor_id) AS mapped_doctors
FROM core.departments d
LEFT JOIN core.doctor_departments dd ON dd.department_id = d.department_id
GROUP BY d.department_id, d.department_name
ORDER BY d.department_name;

SELECT count(*) AS unmapped_original_doctors
FROM core.doctors d
WHERE NOT EXISTS (
    SELECT 1 FROM core.doctor_departments dd WHERE dd.doctor_id = d.doctor_id
);

-- 10 | Original billing-to-treatment-to-appointment patient consistency.
--      Expected mismatches = 0; original source anomalies are preserved separately.
SELECT count(*) AS billing_patient_mismatches
FROM core.billing b
JOIN core.treatments t ON t.treatment_id = b.treatment_id
JOIN core.appointments a ON a.appointment_id = t.appointment_id
WHERE b.patient_id IS DISTINCT FROM a.patient_id;

-- 11 | Existing original treatment/appointment status exceptions (informational).
--      Previously identified: 154 treatments on non-completed appointments.
SELECT a.status AS appointment_status, count(*) AS treatment_count
FROM core.treatments t
JOIN core.appointments a ON a.appointment_id = t.appointment_id
GROUP BY a.status
ORDER BY a.status;

-- 12 | Original billing baseline (informational; preserve existing source rows).
SELECT payment_status, count(*) AS bills, sum(amount) AS billed_amount
FROM core.billing
GROUP BY payment_status
ORDER BY payment_status;

-- 13 | Provenance collisions by ID pattern in audit table.
--      A nonzero count requires inspection; this does not inspect CSV contents.
SELECT entity_name, source_type, count(*) AS existing_prefixed_provenance
FROM audit.record_provenance
WHERE (entity_name = 'patients' AND record_id LIKE 'SP%')
   OR (entity_name = 'doctors' AND record_id LIKE 'SD%')
   OR (entity_name = 'appointments' AND record_id LIKE 'SA%')
   OR (entity_name = 'treatments' AND record_id LIKE 'ST%')
   OR (entity_name = 'billing' AND record_id LIKE 'SB%')
GROUP BY entity_name, source_type
ORDER BY entity_name, source_type;

-- 14 | Existing audit run history (count only; no assumptions about column names).
SELECT 'audit.etl_runs' AS audit_table, count(*) AS rows FROM audit.etl_runs
UNION ALL SELECT 'audit.data_quality_results', count(*) FROM audit.data_quality_results;

-- IMPORTANT:
-- * This is a database-side preflight, not an exact CSV-to-DB ID anti-join.
-- * Exact synthetic ID collisions require staging the CSV IDs or comparing via Python.
-- * If any table/schema is missing, later queries may error; resolve before importing.
-- * No INSERT/UPDATE/DELETE/TRUNCATE/CREATE statements are used.
