
-- ============================================================
-- Project : MediPulse 360
-- Script  : 04_Load_Core_Data.sql
-- Database: medipulse360_db
-- Purpose : Load original hospital data into core schema
-- Source  : raw schema (original Kaggle CSV records)
-- ============================================================

BEGIN;

-- ============================================================
-- 01. LOAD PATIENTS
-- ============================================================

INSERT INTO core.patients (
    patient_id,
    first_name,
    last_name,
    gender,
    date_of_birth,
    contact_number,
    address,
    registration_date,
    insurance_provider,
    insurance_number,
    email
)
SELECT
    NULLIF(TRIM(patient_id), ''),
    NULLIF(TRIM(first_name), ''),
    NULLIF(TRIM(last_name), ''),
    NULLIF(TRIM(gender), ''),
    NULLIF(TRIM(date_of_birth), '')::DATE,
    NULLIF(TRIM(contact_number), ''),
    NULLIF(TRIM(address), ''),
    NULLIF(TRIM(registration_date), '')::DATE,
    NULLIF(TRIM(insurance_provider), ''),
    NULLIF(TRIM(insurance_number), ''),
    NULLIF(TRIM(email), '')
FROM raw.patients
ON CONFLICT (patient_id) DO NOTHING;


-- ============================================================
-- 02. LOAD DOCTORS
-- ============================================================

INSERT INTO core.doctors (
    doctor_id,
    first_name,
    last_name,
    specialization,
    phone_number,
    years_experience,
    hospital_branch,
    email
)
SELECT
    NULLIF(TRIM(doctor_id), ''),
    NULLIF(TRIM(first_name), ''),
    NULLIF(TRIM(last_name), ''),
    NULLIF(TRIM(specialization), ''),
    NULLIF(TRIM(phone_number), ''),
    NULLIF(TRIM(years_experience), '')::INTEGER,
    NULLIF(TRIM(hospital_branch), ''),
    NULLIF(TRIM(email), '')
FROM raw.doctors
ON CONFLICT (doctor_id) DO NOTHING;


-- ============================================================
-- 03. LOAD APPOINTMENTS
-- ============================================================

INSERT INTO core.appointments (
    appointment_id,
    patient_id,
    doctor_id,
    appointment_date,
    appointment_time,
    reason_for_visit,
    status
)
SELECT
    NULLIF(TRIM(appointment_id), ''),
    NULLIF(TRIM(patient_id), ''),
    NULLIF(TRIM(doctor_id), ''),
    NULLIF(TRIM(appointment_date), '')::DATE,
    NULLIF(TRIM(appointment_time), '')::TIME,
    NULLIF(TRIM(reason_for_visit), ''),
    NULLIF(TRIM(status), '')
FROM raw.appointments
ON CONFLICT (appointment_id) DO NOTHING;


-- ============================================================
-- 04. LOAD TREATMENTS
-- ============================================================

INSERT INTO core.treatments (
    treatment_id,
    appointment_id,
    treatment_type,
    description,
    cost,
    treatment_date
)
SELECT
    NULLIF(TRIM(treatment_id), ''),
    NULLIF(TRIM(appointment_id), ''),
    NULLIF(TRIM(treatment_type), ''),
    NULLIF(TRIM(description), ''),
    NULLIF(TRIM(cost), '')::NUMERIC(12,2),
    NULLIF(TRIM(treatment_date), '')::DATE
FROM raw.treatments
ON CONFLICT (treatment_id) DO NOTHING;


-- ============================================================
-- 05. LOAD BILLING
-- ============================================================

INSERT INTO core.billing (
    bill_id,
    patient_id,
    treatment_id,
    bill_date,
    amount,
    payment_method,
    payment_status
)
SELECT
    NULLIF(TRIM(bill_id), ''),
    NULLIF(TRIM(patient_id), ''),
    NULLIF(TRIM(treatment_id), ''),
    NULLIF(TRIM(bill_date), '')::DATE,
    NULLIF(TRIM(amount), '')::NUMERIC(12,2),
    NULLIF(TRIM(payment_method), ''),
    NULLIF(TRIM(payment_status), '')
FROM raw.billing
ON CONFLICT (bill_id) DO NOTHING;

COMMIT;


-- ============================================================
-- 06. VERIFY CORE RECORD COUNTS
-- ============================================================

SELECT 'patients' AS table_name,
       COUNT(*) AS total_records
FROM core.patients

UNION ALL

SELECT 'doctors', COUNT(*)
FROM core.doctors

UNION ALL

SELECT 'appointments', COUNT(*)
FROM core.appointments

UNION ALL

SELECT 'treatments', COUNT(*)
FROM core.treatments

UNION ALL

SELECT 'billing', COUNT(*)
FROM core.billing;
