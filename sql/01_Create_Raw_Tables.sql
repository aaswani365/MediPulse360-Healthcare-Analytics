-- MediPulse 360 | Phase 2 | PostgreSQL 18
-- Run against medipulse360_db in pgAdmin Query Tool.
-- Raw columns are TEXT intentionally to preserve source CSV values.
-- Safe to rerun: existing tables and their data are not dropped.
CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.patients (
 patient_id TEXT, first_name TEXT, last_name TEXT, gender TEXT,
 date_of_birth TEXT, contact_number TEXT, address TEXT,
 registration_date TEXT, insurance_provider TEXT, insurance_number TEXT, email TEXT
);

CREATE TABLE IF NOT EXISTS raw.doctors (
 doctor_id TEXT, first_name TEXT, last_name TEXT, specialization TEXT,
 phone_number TEXT, years_experience TEXT, hospital_branch TEXT, email TEXT
);

CREATE TABLE IF NOT EXISTS raw.appointments (
 appointment_id TEXT, patient_id TEXT, doctor_id TEXT, appointment_date TEXT,
 appointment_time TEXT, reason_for_visit TEXT, status TEXT
);

CREATE TABLE IF NOT EXISTS raw.treatments (
 treatment_id TEXT, appointment_id TEXT, treatment_type TEXT,
 description TEXT, cost TEXT, treatment_date TEXT
);

CREATE TABLE IF NOT EXISTS raw.billing (
 bill_id TEXT, patient_id TEXT, treatment_id TEXT, bill_date TEXT,
 amount TEXT, payment_method TEXT, payment_status TEXT
);

-- Confirm raw tables exist before importing.
SELECT table_name
FROM information_schema.tables
WHERE table_schema = 'raw' AND table_type = 'BASE TABLE'
ORDER BY table_name;
