-- ============================================================================
-- MediPulse 360 | Script 16 | Independent Post-Import Validation
-- Database: medipulse360_db | PostgreSQL 18+
-- Execution: pgAdmin 4 > Query Tool | READ ONLY
-- Run after Script 15 reports SUCCESS. Does not change database data.
-- IMPORTANT: Synthetic data must remain labeled as Synthetic in all reporting.
-- ============================================================================

BEGIN TRANSACTION READ ONLY;

-- 00. Confirm target database and execution context.
SELECT current_database() AS database_name,
       current_user AS executed_by,
       CURRENT_TIMESTAMP AS checked_at,
       CASE WHEN current_database() = 'medipulse360_db' THEN 'PASS' ELSE 'FAIL' END AS status;

-- 01. Expected core table row counts (original + synthetic).
WITH expected(table_name, expected_rows) AS (
    VALUES ('patients',15000::bigint),('doctors',150),('appointments',50000),
           ('treatments',35000),('billing',35000),('doctor_schedules',29457),
           ('payment_transactions',34800),('patient_feedback',21654),
           ('doctor_departments',150),('departments',12)
), actual(table_name, actual_rows) AS (
    SELECT 'patients',count(*) FROM core.patients UNION ALL
    SELECT 'doctors',count(*) FROM core.doctors UNION ALL
    SELECT 'appointments',count(*) FROM core.appointments UNION ALL
    SELECT 'treatments',count(*) FROM core.treatments UNION ALL
    SELECT 'billing',count(*) FROM core.billing UNION ALL
    SELECT 'doctor_schedules',count(*) FROM core.doctor_schedules UNION ALL
    SELECT 'payment_transactions',count(*) FROM core.payment_transactions UNION ALL
    SELECT 'patient_feedback',count(*) FROM core.patient_feedback UNION ALL
    SELECT 'doctor_departments',count(*) FROM core.doctor_departments UNION ALL
    SELECT 'departments',count(*) FROM core.departments
)
SELECT e.table_name,e.expected_rows,a.actual_rows,
       CASE WHEN a.actual_rows=e.expected_rows THEN 'PASS' ELSE 'FAIL' END AS status
FROM expected e JOIN actual a USING(table_name)
UNION ALL
SELECT 'TOTAL_CORE',sum(e.expected_rows),sum(a.actual_rows),
       CASE WHEN sum(e.expected_rows)=sum(a.actual_rows) THEN 'PASS' ELSE 'FAIL' END
FROM expected e JOIN actual a USING(table_name)
ORDER BY table_name;

-- 02. Provenance: expected 660 original records and 220,563 synthetic records.
-- Synthetic = 220,401 CSV records + 140 doctor mappings + 22 pre-existing
-- department/master mappings. Total provenance = 221,223.
WITH expected(source_type, expected_rows) AS (
    VALUES ('Original',660::bigint),('Synthetic',220563::bigint)
), actual AS (
    SELECT source_type,count(*) AS actual_rows FROM audit.record_provenance GROUP BY source_type
)
SELECT e.source_type,e.expected_rows,coalesce(a.actual_rows,0) AS actual_rows,
       CASE WHEN e.expected_rows=coalesce(a.actual_rows,0) THEN 'PASS' ELSE 'FAIL' END AS status
FROM expected e LEFT JOIN actual a USING(source_type)
UNION ALL
SELECT 'TOTAL',221223,(SELECT count(*) FROM audit.record_provenance),
       CASE WHEN (SELECT count(*) FROM audit.record_provenance)=221223 THEN 'PASS' ELSE 'FAIL' END;

-- 03. Synthetic batch provenance by entity (including doctor mappings).
WITH expected(entity_name, expected_rows) AS (
    VALUES ('patients',14950::bigint),('doctors',140),('appointments',49800),
           ('treatments',34800),('billing',34800),('doctor_schedules',29457),
           ('payment_transactions',34800),('patient_feedback',21654),
           ('doctor_departments',140)
), actual AS (
    SELECT entity_name,count(*) AS actual_rows
    FROM audit.record_provenance
    WHERE generation_batch_id='synthetic_initial_2026_v1'
    GROUP BY entity_name
)
SELECT e.entity_name,e.expected_rows,coalesce(a.actual_rows,0) AS actual_rows,
       CASE WHEN e.expected_rows=coalesce(a.actual_rows,0) THEN 'PASS' ELSE 'FAIL' END AS status
FROM expected e LEFT JOIN actual a USING(entity_name)
UNION ALL
SELECT 'TOTAL_BATCH',220541,
       (SELECT count(*) FROM audit.record_provenance WHERE generation_batch_id='synthetic_initial_2026_v1'),
       CASE WHEN (SELECT count(*) FROM audit.record_provenance WHERE generation_batch_id='synthetic_initial_2026_v1')=220541
            THEN 'PASS' ELSE 'FAIL' END
ORDER BY entity_name;

-- 04. Audit: run 3 should be Succeeded with 220,541 inserted (CSV + mappings).
SELECT run_id,pipeline_name,batch_id,run_status,rows_read,rows_inserted,
       rows_rejected,started_at,finished_at,
       CASE WHEN run_id=3
                  AND pipeline_name='medipulse360_synthetic_initial_load'
                  AND batch_id='synthetic_initial_2026_v1'
                  AND run_status='Succeeded'
                  AND rows_read=220401 AND rows_inserted=220541
                  AND coalesce(rows_rejected,0)=0 AND finished_at IS NOT NULL
            THEN 'PASS' ELSE 'FAIL' END AS status
FROM audit.etl_runs WHERE run_id=3;

-- 05. Primary-key uniqueness and null checks, independently of constraints.
WITH checks(table_name,total_rows,distinct_ids,null_ids) AS (
 SELECT 'patients',count(*),count(DISTINCT patient_id),count(*) FILTER(WHERE patient_id IS NULL) FROM core.patients UNION ALL
 SELECT 'doctors',count(*),count(DISTINCT doctor_id),count(*) FILTER(WHERE doctor_id IS NULL) FROM core.doctors UNION ALL
 SELECT 'appointments',count(*),count(DISTINCT appointment_id),count(*) FILTER(WHERE appointment_id IS NULL) FROM core.appointments UNION ALL
 SELECT 'treatments',count(*),count(DISTINCT treatment_id),count(*) FILTER(WHERE treatment_id IS NULL) FROM core.treatments UNION ALL
 SELECT 'billing',count(*),count(DISTINCT bill_id),count(*) FILTER(WHERE bill_id IS NULL) FROM core.billing UNION ALL
 SELECT 'doctor_schedules',count(*),count(DISTINCT schedule_id),count(*) FILTER(WHERE schedule_id IS NULL) FROM core.doctor_schedules UNION ALL
 SELECT 'payment_transactions',count(*),count(DISTINCT transaction_id),count(*) FILTER(WHERE transaction_id IS NULL) FROM core.payment_transactions UNION ALL
 SELECT 'patient_feedback',count(*),count(DISTINCT feedback_id),count(*) FILTER(WHERE feedback_id IS NULL) FROM core.patient_feedback UNION ALL
 SELECT 'departments',count(*),count(DISTINCT department_id),count(*) FILTER(WHERE department_id IS NULL) FROM core.departments
)
SELECT *,CASE WHEN total_rows=distinct_ids AND null_ids=0 THEN 'PASS' ELSE 'FAIL' END AS status
FROM checks ORDER BY table_name;

-- 06. Orphan foreign-key references: all orphan counts must be zero.
WITH checks(check_name,orphan_rows) AS (
 SELECT 'appointments -> patients',count(*) FROM core.appointments a LEFT JOIN core.patients p ON p.patient_id=a.patient_id WHERE p.patient_id IS NULL UNION ALL
 SELECT 'appointments -> doctors',count(*) FROM core.appointments a LEFT JOIN core.doctors d ON d.doctor_id=a.doctor_id WHERE d.doctor_id IS NULL UNION ALL
 SELECT 'treatments -> appointments',count(*) FROM core.treatments t LEFT JOIN core.appointments a ON a.appointment_id=t.appointment_id WHERE a.appointment_id IS NULL UNION ALL
 SELECT 'billing -> patients',count(*) FROM core.billing b LEFT JOIN core.patients p ON p.patient_id=b.patient_id WHERE p.patient_id IS NULL UNION ALL
 SELECT 'billing -> treatments',count(*) FROM core.billing b LEFT JOIN core.treatments t ON t.treatment_id=b.treatment_id WHERE t.treatment_id IS NULL UNION ALL
 SELECT 'doctor_schedules -> doctors',count(*) FROM core.doctor_schedules s LEFT JOIN core.doctors d ON d.doctor_id=s.doctor_id WHERE d.doctor_id IS NULL UNION ALL
 SELECT 'doctor_schedules -> departments',count(*) FROM core.doctor_schedules s LEFT JOIN core.departments d ON d.department_id=s.department_id WHERE d.department_id IS NULL UNION ALL
 SELECT 'payment_transactions -> billing',count(*) FROM core.payment_transactions t LEFT JOIN core.billing b ON b.bill_id=t.bill_id WHERE b.bill_id IS NULL UNION ALL
 SELECT 'patient_feedback -> appointments',count(*) FROM core.patient_feedback f LEFT JOIN core.appointments a ON a.appointment_id=f.appointment_id WHERE a.appointment_id IS NULL UNION ALL
 SELECT 'patient_feedback -> patients',count(*) FROM core.patient_feedback f LEFT JOIN core.patients p ON p.patient_id=f.patient_id WHERE p.patient_id IS NULL UNION ALL
 SELECT 'doctor_departments -> doctors',count(*) FROM core.doctor_departments m LEFT JOIN core.doctors d ON d.doctor_id=m.doctor_id WHERE d.doctor_id IS NULL UNION ALL
 SELECT 'doctor_departments -> departments',count(*) FROM core.doctor_departments m LEFT JOIN core.departments d ON d.department_id=m.department_id WHERE d.department_id IS NULL
)
SELECT check_name,orphan_rows,CASE WHEN orphan_rows=0 THEN 'PASS' ELSE 'FAIL' END AS status
FROM checks ORDER BY check_name;

-- 07. Cross-entity consistency: a bill's patient must match the treatment's appointment patient;
-- feedback patient must match its appointment patient.
WITH checks(check_name,mismatch_rows) AS (
 SELECT 'billing patient vs treatment appointment',count(*)
 FROM core.billing b JOIN core.treatments t ON t.treatment_id=b.treatment_id
 JOIN core.appointments a ON a.appointment_id=t.appointment_id
 WHERE b.patient_id IS DISTINCT FROM a.patient_id
 UNION ALL
 SELECT 'feedback patient vs appointment',count(*)
 FROM core.patient_feedback f JOIN core.appointments a ON a.appointment_id=f.appointment_id
 WHERE f.patient_id IS DISTINCT FROM a.patient_id
)
SELECT check_name,mismatch_rows,CASE WHEN mismatch_rows=0 THEN 'PASS' ELSE 'FAIL' END AS status FROM checks;

-- 08. Numeric integrity and appointment/schedule timing sanity.
WITH checks(check_name,invalid_rows) AS (
 SELECT 'negative treatment cost',count(*) FROM core.treatments WHERE cost<0 UNION ALL
 SELECT 'negative bill amount',count(*) FROM core.billing WHERE amount<0 UNION ALL
 SELECT 'negative transaction amount',count(*) FROM core.payment_transactions WHERE transaction_amount<0 UNION ALL
 SELECT 'feedback rating outside 1..5',count(*) FROM core.patient_feedback WHERE rating IS NOT NULL AND rating NOT BETWEEN 1 AND 5 UNION ALL
 SELECT 'schedule start >= end',count(*) FROM core.doctor_schedules WHERE start_time IS NOT NULL AND end_time IS NOT NULL AND start_time>=end_time UNION ALL
 SELECT 'schedule slot minutes <= 0',count(*) FROM core.doctor_schedules WHERE slot_minutes IS NOT NULL AND slot_minutes<=0
)
SELECT check_name,invalid_rows,CASE WHEN invalid_rows=0 THEN 'PASS' ELSE 'FAIL' END AS status FROM checks;

-- 09. Financial and operational summary (INFORMATIONAL, not a reconciliation rule).
-- Amounts here include ORIGINAL + SYNTHETIC rows. Do not confuse bill status
-- with transaction status; pending/failed attempts are not collected cash.
SELECT 'ALL_BILLING' AS metric_scope,count(*) AS record_count,
       sum(amount)::numeric(18,2) AS total_amount
FROM core.billing
UNION ALL
SELECT 'ALL_TRANSACTIONS',count(*),sum(transaction_amount)::numeric(18,2)
FROM core.payment_transactions
UNION ALL
SELECT 'ALL_TREATMENTS',count(*),sum(cost)::numeric(18,2)
FROM core.treatments;

SELECT payment_status,count(*) AS bill_count,sum(amount)::numeric(18,2) AS billed_amount
FROM core.billing GROUP BY payment_status ORDER BY payment_status;
SELECT transaction_status,count(*) AS transaction_count,
       sum(transaction_amount)::numeric(18,2) AS recorded_transaction_amount
FROM core.payment_transactions GROUP BY transaction_status ORDER BY transaction_status;
SELECT status AS appointment_status,count(*) AS appointment_count
FROM core.appointments GROUP BY status ORDER BY status;

-- 10. Independent financial cross-check for SYNTHETIC billing.
-- Known synthetic CSV target billed amount: INR 83,985,665.52.
-- This tests the imported synthetic bill IDs via provenance, not original bills.
WITH actual AS (
 SELECT count(*) AS bill_count,coalesce(sum(b.amount),0)::numeric(18,2) AS billed_amount
 FROM core.billing b JOIN audit.record_provenance p
 ON p.entity_name='billing' AND p.record_id=b.bill_id
 WHERE p.generation_batch_id='synthetic_initial_2026_v1'
)
SELECT bill_count,billed_amount,34800 AS expected_bill_count,
       83985665.52::numeric(18,2) AS expected_billed_amount,
       CASE WHEN bill_count=34800 AND billed_amount=83985665.52 THEN 'PASS' ELSE 'FAIL' END AS status
FROM actual;

-- 11. Synthetic provenance points to real records: 0 missing rows expected.
WITH checks(entity_name,missing_rows) AS (
 SELECT 'patients',count(*) FROM audit.record_provenance p LEFT JOIN core.patients x ON x.patient_id=p.record_id WHERE p.generation_batch_id='synthetic_initial_2026_v1' AND p.entity_name='patients' AND x.patient_id IS NULL UNION ALL
 SELECT 'doctors',count(*) FROM audit.record_provenance p LEFT JOIN core.doctors x ON x.doctor_id=p.record_id WHERE p.generation_batch_id='synthetic_initial_2026_v1' AND p.entity_name='doctors' AND x.doctor_id IS NULL UNION ALL
 SELECT 'appointments',count(*) FROM audit.record_provenance p LEFT JOIN core.appointments x ON x.appointment_id=p.record_id WHERE p.generation_batch_id='synthetic_initial_2026_v1' AND p.entity_name='appointments' AND x.appointment_id IS NULL UNION ALL
 SELECT 'treatments',count(*) FROM audit.record_provenance p LEFT JOIN core.treatments x ON x.treatment_id=p.record_id WHERE p.generation_batch_id='synthetic_initial_2026_v1' AND p.entity_name='treatments' AND x.treatment_id IS NULL UNION ALL
 SELECT 'billing',count(*) FROM audit.record_provenance p LEFT JOIN core.billing x ON x.bill_id=p.record_id WHERE p.generation_batch_id='synthetic_initial_2026_v1' AND p.entity_name='billing' AND x.bill_id IS NULL UNION ALL
 SELECT 'doctor_schedules',count(*) FROM audit.record_provenance p LEFT JOIN core.doctor_schedules x ON x.schedule_id=p.record_id WHERE p.generation_batch_id='synthetic_initial_2026_v1' AND p.entity_name='doctor_schedules' AND x.schedule_id IS NULL UNION ALL
 SELECT 'payment_transactions',count(*) FROM audit.record_provenance p LEFT JOIN core.payment_transactions x ON x.transaction_id=p.record_id WHERE p.generation_batch_id='synthetic_initial_2026_v1' AND p.entity_name='payment_transactions' AND x.transaction_id IS NULL UNION ALL
 SELECT 'patient_feedback',count(*) FROM audit.record_provenance p LEFT JOIN core.patient_feedback x ON x.feedback_id=p.record_id WHERE p.generation_batch_id='synthetic_initial_2026_v1' AND p.entity_name='patient_feedback' AND x.feedback_id IS NULL UNION ALL
 SELECT 'doctor_departments',count(*) FROM audit.record_provenance p LEFT JOIN core.doctor_departments x ON (x.doctor_id||'|'||x.department_id)=p.record_id WHERE p.generation_batch_id='synthetic_initial_2026_v1' AND p.entity_name='doctor_departments' AND x.doctor_id IS NULL
)
SELECT entity_name,missing_rows,CASE WHEN missing_rows=0 THEN 'PASS' ELSE 'FAIL' END AS status FROM checks ORDER BY entity_name;

-- 12. Summary: automatically combine core count + provenance + audit + orphan checks.
-- The detailed result sets above remain authoritative for other validations.
WITH expected(table_name,expected_rows) AS (
 VALUES ('patients',15000::bigint),('doctors',150),('appointments',50000),
 ('treatments',35000),('billing',35000),('doctor_schedules',29457),
 ('payment_transactions',34800),('patient_feedback',21654),
 ('doctor_departments',150),('departments',12)
), actual(table_name,actual_rows) AS (
 SELECT 'patients',count(*) FROM core.patients UNION ALL
 SELECT 'doctors',count(*) FROM core.doctors UNION ALL
 SELECT 'appointments',count(*) FROM core.appointments UNION ALL
 SELECT 'treatments',count(*) FROM core.treatments UNION ALL
 SELECT 'billing',count(*) FROM core.billing UNION ALL
 SELECT 'doctor_schedules',count(*) FROM core.doctor_schedules UNION ALL
 SELECT 'payment_transactions',count(*) FROM core.payment_transactions UNION ALL
 SELECT 'patient_feedback',count(*) FROM core.patient_feedback UNION ALL
 SELECT 'doctor_departments',count(*) FROM core.doctor_departments UNION ALL
 SELECT 'departments',count(*) FROM core.departments
), checks AS (
 SELECT 'Core table row counts' AS check_name,
        bool_and(e.expected_rows=a.actual_rows) AS passed FROM expected e JOIN actual a USING(table_name)
 UNION ALL
 SELECT 'Provenance total',count(*)=221223 FROM audit.record_provenance
 UNION ALL
 SELECT 'Original provenance',count(*)=660 FROM audit.record_provenance WHERE source_type='Original'
 UNION ALL
 SELECT 'Synthetic batch provenance',count(*)=220541 FROM audit.record_provenance WHERE generation_batch_id='synthetic_initial_2026_v1'
 UNION ALL
 SELECT 'ETL run 3 succeeded',count(*)=1 FROM audit.etl_runs WHERE run_id=3 AND run_status='Succeeded' AND rows_inserted=220541
 UNION ALL
 SELECT 'Appointment patient references',count(*)=0 FROM core.appointments a LEFT JOIN core.patients p ON p.patient_id=a.patient_id WHERE p.patient_id IS NULL
 UNION ALL
 SELECT 'Appointment doctor references',count(*)=0 FROM core.appointments a LEFT JOIN core.doctors d ON d.doctor_id=a.doctor_id WHERE d.doctor_id IS NULL
 UNION ALL
 SELECT 'Billing treatment references',count(*)=0 FROM core.billing b LEFT JOIN core.treatments t ON t.treatment_id=b.treatment_id WHERE t.treatment_id IS NULL
 UNION ALL
 SELECT 'Transaction billing references',count(*)=0 FROM core.payment_transactions t LEFT JOIN core.billing b ON b.bill_id=t.bill_id WHERE b.bill_id IS NULL
)
SELECT check_name,CASE WHEN passed THEN 'PASS' ELSE 'FAIL' END AS status FROM checks
UNION ALL
SELECT 'SUMMARY: '||count(*) FILTER(WHERE passed)::text||'/'||count(*)::text||' checks passed',
       CASE WHEN bool_and(passed) THEN 'PASS' ELSE 'FAIL' END
FROM checks ORDER BY check_name;

COMMIT;
-- END OF SCRIPT 16. Review ALL result sets, not only the final summary.
