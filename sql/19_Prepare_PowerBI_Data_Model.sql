-- ============================================================================
-- MediPulse 360 | Script 19 | Power BI Data Model Preparation
-- Database: medipulse360_db | PostgreSQL 18+ | Run after Script 18 passes
-- Creates/replaces reporting views ONLY in analytics schema; no core data edits.
-- Synthetic data is for portfolio demonstration, not real clinical outcomes.
-- ============================================================================
BEGIN;
DO $$ BEGIN
  IF current_database() <> 'medipulse360_db' THEN
    RAISE EXCEPTION 'Wrong database: %', current_database();
  END IF;
  IF to_regclass('analytics.vw_appointments') IS NULL
     OR to_regclass('analytics.vw_billing') IS NULL THEN
    RAISE EXCEPTION 'Run Script 17 and Script 18 first';
  END IF;
END $$;

-- Date dimension: one row per date. Calendar dates deliberately cover the
-- known source horizon and 2027 for future demonstrations. Adjust as data grows.
CREATE OR REPLACE VIEW analytics.pbi_dim_date AS
SELECT d::date AS date_key,
       EXTRACT(YEAR FROM d)::integer AS calendar_year,
       EXTRACT(QUARTER FROM d)::integer AS calendar_quarter,
       EXTRACT(MONTH FROM d)::integer AS month_number,
       TO_CHAR(d,'Mon') AS month_short,
       TO_CHAR(d,'YYYY-MM') AS year_month,
       EXTRACT(ISODOW FROM d)::integer AS iso_weekday_number,
       TO_CHAR(d,'Dy') AS weekday_short,
       CASE WHEN EXTRACT(ISODOW FROM d) IN (6,7) THEN TRUE ELSE FALSE END AS is_weekend
FROM generate_series(date '2021-01-01',date '2027-12-31',interval '1 day') AS g(d);

-- Dimensions are one row per business key. Doctor department is a CURRENT
-- primary assignment, not a historical attribution for older appointments.
CREATE OR REPLACE VIEW analytics.pbi_dim_patient AS
SELECT patient_id,gender,date_of_birth,registration_date,insurance_provider,
       age_years,source_type
FROM analytics.vw_patients;

CREATE OR REPLACE VIEW analytics.pbi_dim_department AS
SELECT department_id,department_name
FROM core.departments;

CREATE OR REPLACE VIEW analytics.pbi_dim_doctor AS
SELECT d.doctor_id,concat_ws(' ',d.first_name,d.last_name) AS doctor_name,
       d.specialization,d.hospital_branch,d.years_experience,
       primary_dept.department_id AS primary_department_id
FROM core.doctors d
LEFT JOIN LATERAL (
  SELECT dd.department_id
  FROM core.doctor_departments dd
  WHERE dd.doctor_id=d.doctor_id
  ORDER BY dd.is_primary DESC,dd.department_id
  LIMIT 1
) primary_dept ON TRUE;

-- Independent facts: keep each native grain. Avoid joining these facts to
-- each other in Power BI, which can multiply bill and appointment amounts.
CREATE OR REPLACE VIEW analytics.pbi_fact_appointments AS
SELECT appointment_id,patient_id,doctor_id,department_id,
       appointment_date,appointment_time,appointment_status,
       reason_for_visit,source_type,is_completed,is_cancelled,is_no_show
FROM analytics.vw_appointments;

CREATE OR REPLACE VIEW analytics.pbi_fact_treatments AS
SELECT treatment_id,appointment_id,patient_id,doctor_id,treatment_date,
       treatment_type,treatment_cost,appointment_status,source_type
FROM analytics.vw_treatments;

-- Exactly one row per bill; collections are preaggregated by bill in Script 17.
-- For original bills without transactions, outstanding_amount remains NULL.
CREATE OR REPLACE VIEW analytics.pbi_fact_billing AS
SELECT bill_id,patient_id,treatment_id,appointment_id,doctor_id,bill_date,
       billed_amount,bill_payment_method,bill_payment_status,source_type,
       payment_attempt_count,successful_attempts,collected_amount,
       pending_attempt_amount,failed_attempt_amount,refunded_attempt_amount,
       outstanding_amount,has_transaction_history
FROM analytics.vw_billing;

-- Payment attempts are separate from bill facts: do not sum billed_amount
-- from a transaction-grain table. Only successful_collection represents cash.
CREATE OR REPLACE VIEW analytics.pbi_fact_payment_transactions AS
SELECT transaction_id,bill_id,patient_id,bill_date,transaction_at,
       transaction_at::date AS transaction_date,
       transaction_amount,payment_method,transaction_status,failure_reason,
       successful_collection,source_type
FROM analytics.vw_payment_transactions;

CREATE OR REPLACE VIEW analytics.pbi_fact_feedback AS
SELECT feedback_id,appointment_id,patient_id,doctor_id,appointment_date,
       submitted_at,submitted_at::date AS submitted_date,
       rating,feedback_category,source_type
FROM analytics.vw_patient_feedback;

-- Schedules represent planned capacity, not actual doctor attendance.
CREATE OR REPLACE VIEW analytics.pbi_fact_doctor_schedules AS
SELECT schedule_id,doctor_id,department_id,schedule_date,start_time,end_time,
       slot_minutes,schedule_status,planned_minutes,theoretical_available_slots,
       source_type
FROM analytics.vw_doctor_schedules;
COMMIT;

-- ============================================================================
-- Independent validation. Expect 10/10 PASS. If a FAIL appears, stop here.
-- ============================================================================
WITH checks AS (
 SELECT 'pbi_dim_patient' AS object_name,COUNT(*) AS actual,15000::bigint AS expected FROM analytics.pbi_dim_patient
 UNION ALL SELECT 'pbi_dim_doctor',COUNT(*),150 FROM analytics.pbi_dim_doctor
 UNION ALL SELECT 'pbi_dim_department',COUNT(*),12 FROM analytics.pbi_dim_department
 UNION ALL SELECT 'pbi_dim_date',COUNT(*),2556 FROM analytics.pbi_dim_date
 UNION ALL SELECT 'pbi_fact_appointments',COUNT(*),50000 FROM analytics.pbi_fact_appointments
 UNION ALL SELECT 'pbi_fact_treatments',COUNT(*),35000 FROM analytics.pbi_fact_treatments
 UNION ALL SELECT 'pbi_fact_billing',COUNT(*),35000 FROM analytics.pbi_fact_billing
 UNION ALL SELECT 'pbi_fact_payment_transactions',COUNT(*),34800 FROM analytics.pbi_fact_payment_transactions
 UNION ALL SELECT 'pbi_fact_feedback',COUNT(*),21654 FROM analytics.pbi_fact_feedback
 UNION ALL SELECT 'pbi_fact_doctor_schedules',COUNT(*),29457 FROM analytics.pbi_fact_doctor_schedules
)
SELECT object_name,actual,expected,
       CASE WHEN actual=expected THEN 'PASS' ELSE 'FAIL' END AS status
FROM checks ORDER BY object_name;

-- Check business-key uniqueness; each should show 0 duplicates and 0 NULLs.
WITH keys AS (
 SELECT 'date' AS object_name,COUNT(*)-COUNT(DISTINCT date_key) AS duplicate_keys,COUNT(*) FILTER(WHERE date_key IS NULL) AS null_keys FROM analytics.pbi_dim_date
 UNION ALL SELECT 'patient',COUNT(*)-COUNT(DISTINCT patient_id),COUNT(*) FILTER(WHERE patient_id IS NULL) FROM analytics.pbi_dim_patient
 UNION ALL SELECT 'doctor',COUNT(*)-COUNT(DISTINCT doctor_id),COUNT(*) FILTER(WHERE doctor_id IS NULL) FROM analytics.pbi_dim_doctor
 UNION ALL SELECT 'department',COUNT(*)-COUNT(DISTINCT department_id),COUNT(*) FILTER(WHERE department_id IS NULL) FROM analytics.pbi_dim_department
 UNION ALL SELECT 'appointments',COUNT(*)-COUNT(DISTINCT appointment_id),COUNT(*) FILTER(WHERE appointment_id IS NULL) FROM analytics.pbi_fact_appointments
 UNION ALL SELECT 'treatments',COUNT(*)-COUNT(DISTINCT treatment_id),COUNT(*) FILTER(WHERE treatment_id IS NULL) FROM analytics.pbi_fact_treatments
 UNION ALL SELECT 'billing',COUNT(*)-COUNT(DISTINCT bill_id),COUNT(*) FILTER(WHERE bill_id IS NULL) FROM analytics.pbi_fact_billing
 UNION ALL SELECT 'payments',COUNT(*)-COUNT(DISTINCT transaction_id),COUNT(*) FILTER(WHERE transaction_id IS NULL) FROM analytics.pbi_fact_payment_transactions
 UNION ALL SELECT 'feedback',COUNT(*)-COUNT(DISTINCT feedback_id),COUNT(*) FILTER(WHERE feedback_id IS NULL) FROM analytics.pbi_fact_feedback
 UNION ALL SELECT 'schedules',COUNT(*)-COUNT(DISTINCT schedule_id),COUNT(*) FILTER(WHERE schedule_id IS NULL) FROM analytics.pbi_fact_doctor_schedules
)
SELECT *,CASE WHEN duplicate_keys=0 AND null_keys=0 THEN 'PASS' ELSE 'FAIL' END AS status FROM keys ORDER BY object_name;

-- Ensure all fact dates are covered by the date dimension.
WITH all_dates AS (
 SELECT appointment_date AS event_date FROM analytics.pbi_fact_appointments
 UNION ALL SELECT treatment_date FROM analytics.pbi_fact_treatments
 UNION ALL SELECT bill_date FROM analytics.pbi_fact_billing
 UNION ALL SELECT transaction_date FROM analytics.pbi_fact_payment_transactions
 UNION ALL SELECT submitted_date FROM analytics.pbi_fact_feedback
 UNION ALL SELECT schedule_date FROM analytics.pbi_fact_doctor_schedules
)
SELECT COUNT(*) FILTER(WHERE d.date_key IS NULL AND x.event_date IS NOT NULL) AS dates_outside_dimension,
       CASE WHEN COUNT(*) FILTER(WHERE d.date_key IS NULL AND x.event_date IS NOT NULL)=0 THEN 'PASS' ELSE 'FAIL' END AS status
FROM all_dates x LEFT JOIN analytics.pbi_dim_date d ON d.date_key=x.event_date;

-- Reconcile facts to the verified Script 18 baseline.
SELECT COUNT(*) AS bill_count,
       SUM(billed_amount)::numeric(18,2) AS billed_all,
       SUM(collected_amount)::numeric(18,2) AS successful_collections,
       COUNT(*) FILTER(WHERE NOT has_transaction_history) AS bills_without_transactions
FROM analytics.pbi_fact_billing;

-- ============================================================================
-- POWER BI MODEL RELATIONSHIP BLUEPRINT (configure in Model view manually)
-- Use Import mode, single-direction Dim -> Fact, one-to-many, ACTIVE:
--   pbi_dim_date[date_key] -> pbi_fact_appointments[appointment_date]
--   pbi_dim_date[date_key] -> pbi_fact_treatments[treatment_date]
--   pbi_dim_date[date_key] -> pbi_fact_billing[bill_date]
--   pbi_dim_date[date_key] -> pbi_fact_payment_transactions[transaction_date]
--   pbi_dim_date[date_key] -> pbi_fact_feedback[submitted_date]
--   pbi_dim_date[date_key] -> pbi_fact_doctor_schedules[schedule_date]
--   pbi_dim_patient[patient_id] -> appointments / treatments / billing /
--       payment_transactions / feedback [patient_id]
--   pbi_dim_doctor[doctor_id] -> appointments / treatments / billing /
--       feedback / doctor_schedules [doctor_id]
--   pbi_dim_department[department_id] -> appointments / doctor_schedules
--       [department_id]
-- Do NOT add DimDepartment -> DimDoctor when using the direct department-to-
-- fact links above: avoid ambiguous filter paths.
-- Do NOT create active fact-to-fact relationships (appointment -> treatment,
-- treatment -> billing, bill -> payment, etc.). Use DAX with explicit grain
-- or dedicated bridges for advanced cross-fact analysis later.
-- Mark pbi_dim_date as date table on [date_key]; sort month_short by month_number.
-- Source type is per fact; separate source-type slicers will not filter all
-- facts automatically. Implement a shared source dimension later if needed.
-- KPI definitions: COUNTROWS(appointments), SUM(billing[billed_amount]),
-- SUM(billing[collected_amount]), and only covered-bill collection rate:
-- SUMX(FILTER(billing,has_transaction_history),collected_amount) /
-- SUMX(FILTER(billing,has_transaction_history),billed_amount).
-- Note: original 200 bills lack transaction history; never call them unpaid.
-- ============================================================================
