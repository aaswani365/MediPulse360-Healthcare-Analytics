-- ============================================================================
-- MediPulse 360 | Script 17 | Analytics Layer (PostgreSQL 18+)
-- Database: medipulse360_db | Run in pgAdmin 4 AFTER Script 16 passes
-- Creates/replaces reporting VIEWS ONLY. No changes to core/audit records.
-- Source labels are taken from audit.record_provenance (not inferred).
-- IMPORTANT: Synthetic data is demonstration data, not real hospital outcomes.
-- ============================================================================
BEGIN;
DO $$ BEGIN
  IF current_database() <> 'medipulse360_db' THEN
    RAISE EXCEPTION 'Wrong database: %, expected medipulse360_db', current_database();
  END IF;
END $$;
CREATE SCHEMA IF NOT EXISTS analytics;

-- 01. Appointment-level fact; one row per appointment. Department is the
-- doctor's primary department (not a historical as-of-appointment assignment).
CREATE OR REPLACE VIEW analytics.vw_appointments AS
SELECT a.appointment_id, a.patient_id, a.doctor_id,
       a.appointment_date, a.appointment_time, a.status AS appointment_status,
       a.reason_for_visit,
       concat_ws(' ',p.first_name,p.last_name) AS patient_name,
       p.gender AS patient_gender, p.registration_date,
       concat_ws(' ',d.first_name,d.last_name) AS doctor_name,
       d.specialization, d.hospital_branch,
       dept.department_id, dept.department_name,
       COALESCE(pr.source_type,'Unknown') AS source_type,
       CASE WHEN a.status='Completed' THEN 1 ELSE 0 END AS is_completed,
       CASE WHEN a.status='Cancelled' THEN 1 ELSE 0 END AS is_cancelled,
       CASE WHEN a.status='No-show' THEN 1 ELSE 0 END AS is_no_show
FROM core.appointments a
JOIN core.patients p ON p.patient_id=a.patient_id
JOIN core.doctors d ON d.doctor_id=a.doctor_id
LEFT JOIN LATERAL (
    SELECT dd.department_id, dep.department_name
    FROM core.doctor_departments dd
    JOIN core.departments dep ON dep.department_id=dd.department_id
    WHERE dd.doctor_id=a.doctor_id
    ORDER BY dd.is_primary DESC, dd.department_id
    LIMIT 1
) dept ON TRUE
LEFT JOIN audit.record_provenance pr
  ON pr.entity_name='appointments' AND pr.record_id=a.appointment_id;

-- 02. Treatment fact; one row per treatment, never joined to raw payments.
CREATE OR REPLACE VIEW analytics.vw_treatments AS
SELECT t.treatment_id,t.appointment_id,a.patient_id,a.doctor_id,
       t.treatment_date,t.treatment_type,t.cost AS treatment_cost,
       a.status AS appointment_status,
       COALESCE(pr.source_type,'Unknown') AS source_type
FROM core.treatments t
JOIN core.appointments a ON a.appointment_id=t.appointment_id
LEFT JOIN audit.record_provenance pr
  ON pr.entity_name='treatments' AND pr.record_id=t.treatment_id;

-- 03. Payment attempts summarized by bill to avoid multiplying billed amounts.
-- Failed/pending attempts are NOT cash received. Multiple successful attempts
-- are added; inspect duplicate payments/refunds before production use.
CREATE OR REPLACE VIEW analytics.vw_payment_by_bill AS
SELECT b.bill_id,
       COUNT(pt.transaction_id) AS payment_attempt_count,
       COUNT(pt.transaction_id) FILTER (WHERE pt.transaction_status='Successful') AS successful_attempts,
       COALESCE(SUM(pt.transaction_amount) FILTER (WHERE pt.transaction_status='Successful'),0)::numeric(18,2) AS collected_amount,
       COALESCE(SUM(pt.transaction_amount) FILTER (WHERE pt.transaction_status='Pending'),0)::numeric(18,2) AS pending_attempt_amount,
       COALESCE(SUM(pt.transaction_amount) FILTER (WHERE pt.transaction_status='Failed'),0)::numeric(18,2) AS failed_attempt_amount,
       COALESCE(SUM(pt.transaction_amount) FILTER (WHERE pt.transaction_status='Refunded'),0)::numeric(18,2) AS refunded_attempt_amount,
       MAX(pt.transaction_at) AS last_transaction_at
FROM core.billing b
LEFT JOIN core.payment_transactions pt ON pt.bill_id=b.bill_id
GROUP BY b.bill_id;

-- 04. Billing fact: one row per bill. Original bills without transaction
-- records are NOT assumed unpaid. outstanding_amount is NULL in that case.
CREATE OR REPLACE VIEW analytics.vw_billing AS
SELECT b.bill_id,b.patient_id,b.treatment_id,t.appointment_id,
       a.doctor_id,b.bill_date,b.amount AS billed_amount,
       b.payment_method AS bill_payment_method,b.payment_status AS bill_payment_status,
       COALESCE(pr.source_type,'Unknown') AS source_type,
       pb.payment_attempt_count,pb.successful_attempts,pb.collected_amount,
       pb.pending_attempt_amount,pb.failed_attempt_amount,pb.refunded_attempt_amount,
       pb.last_transaction_at,
       CASE WHEN pb.payment_attempt_count > 0
            THEN (b.amount-pb.collected_amount)::numeric(18,2)
            ELSE NULL END AS outstanding_amount,
       CASE WHEN pb.payment_attempt_count > 0 THEN TRUE ELSE FALSE END AS has_transaction_history
FROM core.billing b
JOIN core.treatments t ON t.treatment_id=b.treatment_id
JOIN core.appointments a ON a.appointment_id=t.appointment_id
JOIN analytics.vw_payment_by_bill pb ON pb.bill_id=b.bill_id
LEFT JOIN audit.record_provenance pr
  ON pr.entity_name='billing' AND pr.record_id=b.bill_id;

-- 05. Transaction-level reporting. Count attempts, not unique bills.
CREATE OR REPLACE VIEW analytics.vw_payment_transactions AS
SELECT pt.transaction_id,pt.bill_id,b.patient_id,b.bill_date,
       pt.transaction_at,pt.transaction_amount,pt.payment_method,
       pt.transaction_status,pt.failure_reason,
       COALESCE(pr.source_type,pt.source_type,'Unknown') AS source_type,
       CASE WHEN pt.transaction_status='Successful'
            THEN pt.transaction_amount ELSE 0::numeric END AS successful_collection
FROM core.payment_transactions pt
JOIN core.billing b ON b.bill_id=pt.bill_id
LEFT JOIN audit.record_provenance pr
  ON pr.entity_name='payment_transactions' AND pr.record_id=pt.transaction_id;

-- 06. Feedback-level reporting; do not join directly to appointments when
-- calculating appointment counts (multiple feedback entries are possible).
CREATE OR REPLACE VIEW analytics.vw_patient_feedback AS
SELECT f.feedback_id,f.appointment_id,f.patient_id,a.doctor_id,
       a.appointment_date,f.submitted_at,f.rating,f.feedback_category,
       COALESCE(pr.source_type,f.source_type,'Unknown') AS source_type
FROM core.patient_feedback f
JOIN core.appointments a ON a.appointment_id=f.appointment_id
LEFT JOIN audit.record_provenance pr
  ON pr.entity_name='patient_feedback' AND pr.record_id=f.feedback_id;

-- 07. Schedule intervals, NOT proven attendance or actual utilization.
CREATE OR REPLACE VIEW analytics.vw_doctor_schedules AS
SELECT s.schedule_id,s.doctor_id,s.department_id,dep.department_name,
       s.schedule_date,s.start_time,s.end_time,s.slot_minutes,
       s.schedule_status,
       (EXTRACT(EPOCH FROM (s.end_time-s.start_time))/60)::numeric(12,2) AS planned_minutes,
       CASE WHEN s.schedule_status='Available'
            THEN FLOOR(EXTRACT(EPOCH FROM (s.end_time-s.start_time))/60/s.slot_minutes)::integer
            ELSE 0 END AS theoretical_available_slots,
       COALESCE(pr.source_type,s.source_type,'Unknown') AS source_type
FROM core.doctor_schedules s
LEFT JOIN core.departments dep ON dep.department_id=s.department_id
LEFT JOIN audit.record_provenance pr
  ON pr.entity_name='doctor_schedules' AND pr.record_id=s.schedule_id;

-- 08. Daily appointment scorecard, scoped by appointment provenance.
CREATE OR REPLACE VIEW analytics.vw_daily_appointments AS
SELECT appointment_date,source_type,
       COUNT(*) AS total_appointments,
       COUNT(*) FILTER(WHERE appointment_status='Completed') AS completed_appointments,
       COUNT(*) FILTER(WHERE appointment_status='Cancelled') AS cancelled_appointments,
       COUNT(*) FILTER(WHERE appointment_status='No-show') AS no_show_appointments,
       COUNT(*) FILTER(WHERE appointment_status='Scheduled') AS scheduled_appointments,
       ROUND(100.0*COUNT(*) FILTER(WHERE appointment_status='Completed')/NULLIF(COUNT(*),0),2) AS completion_rate_pct,
       ROUND(100.0*COUNT(*) FILTER(WHERE appointment_status='No-show')/NULLIF(COUNT(*),0),2) AS no_show_rate_pct
FROM analytics.vw_appointments
GROUP BY appointment_date,source_type;

-- 09. Daily billing scorecard, with separate bill/collection measures.
-- 'covered_bill_count' limits the outstanding metric to bills with payment history.
CREATE OR REPLACE VIEW analytics.vw_daily_finance AS
SELECT bill_date,source_type,
       COUNT(*) AS bill_count,
       SUM(billed_amount)::numeric(18,2) AS billed_amount,
       SUM(collected_amount)::numeric(18,2) AS recorded_collections,
       COUNT(*) FILTER(WHERE has_transaction_history) AS covered_bill_count,
       SUM(outstanding_amount)::numeric(18,2) AS outstanding_on_covered_bills,
       ROUND(100.0*SUM(collected_amount)/NULLIF(SUM(billed_amount),0),2) AS recorded_collection_rate_pct
FROM analytics.vw_billing
GROUP BY bill_date,source_type;

-- 10. Patient-level demographics; age measured at CURRENT_DATE (not visit age).
CREATE OR REPLACE VIEW analytics.vw_patients AS
SELECT p.patient_id,p.gender,p.date_of_birth,p.registration_date,
       p.insurance_provider,
       CASE WHEN p.date_of_birth<=CURRENT_DATE
            THEN EXTRACT(YEAR FROM AGE(CURRENT_DATE,p.date_of_birth))::integer
            ELSE NULL END AS age_years,
       COALESCE(pr.source_type,'Unknown') AS source_type
FROM core.patients p
LEFT JOIN audit.record_provenance pr
  ON pr.entity_name='patients' AND pr.record_id=p.patient_id;

-- 11. Quick validation of view row counts (returned after commit below).
COMMIT;

SELECT view_name,actual_rows,expected_rows,
       CASE WHEN actual_rows=expected_rows THEN 'PASS' ELSE 'FAIL' END AS status
FROM (
 SELECT 'vw_appointments' AS view_name,COUNT(*) AS actual_rows,50000::bigint AS expected_rows FROM analytics.vw_appointments
 UNION ALL SELECT 'vw_treatments',COUNT(*),35000 FROM analytics.vw_treatments
 UNION ALL SELECT 'vw_payment_by_bill',COUNT(*),35000 FROM analytics.vw_payment_by_bill
 UNION ALL SELECT 'vw_billing',COUNT(*),35000 FROM analytics.vw_billing
 UNION ALL SELECT 'vw_payment_transactions',COUNT(*),34800 FROM analytics.vw_payment_transactions
 UNION ALL SELECT 'vw_patient_feedback',COUNT(*),21654 FROM analytics.vw_patient_feedback
 UNION ALL SELECT 'vw_doctor_schedules',COUNT(*),29457 FROM analytics.vw_doctor_schedules
 UNION ALL SELECT 'vw_patients',COUNT(*),15000 FROM analytics.vw_patients
) q ORDER BY view_name;

-- Independent finance reconciliation: synthetic billing should match the
-- 34,800 transactions' total amount for the initial synthetic batch.
SELECT COUNT(*) FILTER(WHERE source_type='Synthetic') AS synthetic_bills,
       SUM(billed_amount) FILTER(WHERE source_type='Synthetic')::numeric(18,2) AS synthetic_billed,
       SUM(collected_amount) FILTER(WHERE source_type='Synthetic')::numeric(18,2) AS synthetic_collected,
       COUNT(*) FILTER(WHERE source_type='Original' AND NOT has_transaction_history) AS original_bills_without_transactions
FROM analytics.vw_billing;
