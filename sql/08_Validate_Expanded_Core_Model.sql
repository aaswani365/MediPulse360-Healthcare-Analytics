-- =====================================================================
-- MediPulse 360 | 08_Validate_Expanded_Core_Model.sql
-- PostgreSQL 18 | Database: medipulse360_db
-- Read-only verification of the eight tables created in script 07.
-- Does not INSERT, UPDATE, DELETE, or change schema objects.
-- Execute the whole file in pgAdmin; review each result tab.
-- =====================================================================

-- 01. EXPECTED TABLES: 8 rows; all should report PRESENT.
WITH expected(schema_name, table_name) AS (
    VALUES
      ('core','departments'),
      ('core','doctor_departments'),
      ('core','doctor_schedules'),
      ('core','payment_transactions'),
      ('core','patient_feedback'),
      ('audit','record_provenance'),
      ('audit','etl_runs'),
      ('audit','data_quality_results')
)
SELECT e.schema_name, e.table_name,
       CASE WHEN t.table_name IS NULL THEN 'MISSING' ELSE 'PRESENT' END AS result
FROM expected e
LEFT JOIN information_schema.tables t
  ON t.table_schema=e.schema_name AND t.table_name=e.table_name
 AND t.table_type='BASE TABLE'
ORDER BY e.schema_name, e.table_name;

-- 02. ALL CONSTRAINTS: inspect PK, FK, UNIQUE, CHECK definitions.
SELECT n.nspname AS table_schema,
       c.relname AS table_name,
       con.conname AS constraint_name,
       CASE con.contype
           WHEN 'p' THEN 'PRIMARY KEY'
           WHEN 'f' THEN 'FOREIGN KEY'
           WHEN 'u' THEN 'UNIQUE'
           WHEN 'c' THEN 'CHECK'
           ELSE con.contype::TEXT
       END AS constraint_type,
       pg_get_constraintdef(con.oid) AS definition,
       con.convalidated AS is_validated
FROM pg_constraint con
JOIN pg_class c ON c.oid=con.conrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE (n.nspname='core' AND c.relname IN (
        'departments','doctor_departments','doctor_schedules',
        'payment_transactions','patient_feedback'))
   OR (n.nspname='audit' AND c.relname IN (
        'record_provenance','etl_runs','data_quality_results'))
ORDER BY n.nspname, c.relname, constraint_type, con.conname;

-- 03. PRIMARY KEY CHECK: each of the 8 new tables should have one.
WITH expected(schema_name, table_name) AS (
    VALUES ('core','departments'),('core','doctor_departments'),
           ('core','doctor_schedules'),('core','payment_transactions'),
           ('core','patient_feedback'),('audit','record_provenance'),
           ('audit','etl_runs'),('audit','data_quality_results')
)
SELECT e.schema_name, e.table_name,
       CASE WHEN EXISTS (
           SELECT 1 FROM pg_constraint con
           JOIN pg_class c ON c.oid=con.conrelid
           JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname=e.schema_name AND c.relname=e.table_name
             AND con.contype='p'
       ) THEN 'PASS' ELSE 'FAIL' END AS primary_key_check
FROM expected e ORDER BY e.schema_name, e.table_name;

-- 04. FOREIGN KEYS: expect 8 foreign-key constraints in the new tables.
-- doctor_departments 2, doctor_schedules 2, payment_transactions 1,
-- patient_feedback 2, data_quality_results 1.
SELECT n.nspname AS table_schema,
       c.relname AS table_name,
       con.conname AS fk_name,
       nr.nspname || '.' || cr.relname AS referenced_table,
       pg_get_constraintdef(con.oid) AS definition,
       con.convalidated AS is_validated
FROM pg_constraint con
JOIN pg_class c ON c.oid=con.conrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
JOIN pg_class cr ON cr.oid=con.confrelid
JOIN pg_namespace nr ON nr.oid=cr.relnamespace
WHERE con.contype='f'
  AND ((n.nspname='core' AND c.relname IN (
       'departments','doctor_departments','doctor_schedules',
       'payment_transactions','patient_feedback'))
    OR (n.nspname='audit' AND c.relname IN (
       'record_provenance','etl_runs','data_quality_results')))
ORDER BY table_schema, table_name, fk_name;

-- 05. INDEXES: expect the 8 named secondary indexes created by script 07.
WITH expected(schema_name, index_name) AS (
    VALUES
      ('core','idx_doctor_schedules_doctor_date'),
      ('core','idx_doctor_schedules_department_date'),
      ('core','idx_payment_transactions_bill_time'),
      ('core','idx_patient_feedback_appointment'),
      ('core','idx_patient_feedback_patient'),
      ('audit','idx_provenance_batch'),
      ('audit','idx_etl_runs_pipeline_started'),
      ('audit','idx_dq_results_check_time')
)
SELECT e.schema_name, e.index_name,
       CASE WHEN i.indexname IS NULL THEN 'MISSING' ELSE 'PRESENT' END AS result
FROM expected e
LEFT JOIN pg_indexes i ON i.schemaname=e.schema_name AND i.indexname=e.index_name
ORDER BY e.schema_name, e.index_name;

-- 06. INITIAL NEW-TABLE ROW COUNTS: expected zero before expansion.
SELECT 'core.departments' AS table_name, COUNT(*) AS row_count FROM core.departments
UNION ALL SELECT 'core.doctor_departments', COUNT(*) FROM core.doctor_departments
UNION ALL SELECT 'core.doctor_schedules', COUNT(*) FROM core.doctor_schedules
UNION ALL SELECT 'core.payment_transactions', COUNT(*) FROM core.payment_transactions
UNION ALL SELECT 'core.patient_feedback', COUNT(*) FROM core.patient_feedback
UNION ALL SELECT 'audit.record_provenance', COUNT(*) FROM audit.record_provenance
UNION ALL SELECT 'audit.etl_runs', COUNT(*) FROM audit.etl_runs
UNION ALL SELECT 'audit.data_quality_results', COUNT(*) FROM audit.data_quality_results
ORDER BY table_name;

-- 07. ORIGINAL CORE RECORD COUNTS: expected 50, 10, 200, 200, 200.
SELECT 'core.patients' AS table_name, COUNT(*) AS actual_count, 50 AS expected_count FROM core.patients
UNION ALL SELECT 'core.doctors', COUNT(*), 10 FROM core.doctors
UNION ALL SELECT 'core.appointments', COUNT(*), 200 FROM core.appointments
UNION ALL SELECT 'core.treatments', COUNT(*), 200 FROM core.treatments
UNION ALL SELECT 'core.billing', COUNT(*), 200 FROM core.billing
ORDER BY table_name;

-- 08. BUSINESS-RULE VIEW: expected 154 flagged treatment records.
SELECT appointment_status, COUNT(*) AS exception_count
FROM analytics.vw_treatment_exceptions
GROUP BY appointment_status
ORDER BY exception_count DESC;

-- 09. BILLING RECONCILIATION: expected Paid 64/173424.90,
-- Pending 69/184612.01, Failed 67/193212.94.
SELECT payment_status, COUNT(*) AS bill_count,
       ROUND(SUM(amount),2) AS total_amount
FROM core.billing
GROUP BY payment_status
ORDER BY payment_status;

-- 10. CROSS-TABLE BILLING-PATIENT CONSISTENCY: expected 200 matched, 0 mismatched.
SELECT COUNT(*) AS total_bills,
       COUNT(*) FILTER (WHERE b.patient_id=a.patient_id) AS matched,
       COUNT(*) FILTER (WHERE b.patient_id IS DISTINCT FROM a.patient_id) AS mismatched
FROM core.billing b
JOIN core.treatments t ON t.treatment_id=b.treatment_id
JOIN core.appointments a ON a.appointment_id=t.appointment_id;

-- NOTE: A successful query does not guarantee all business rules are satisfied.
-- This script checks structure and known source-data controls; it does not
-- insert synthetic data or populate audit.record_provenance.
