
-- ============================================================
-- Project : MediPulse 360
-- Script  : 03_Create_Core_Tables.sql
-- Database: medipulse360_db
-- Purpose : Create typed relational hospital tables
-- ============================================================

BEGIN;

-- 1. PATIENTS
CREATE TABLE IF NOT EXISTS core.patients (
    patient_id VARCHAR(20) PRIMARY KEY,
    first_name VARCHAR(100),
    last_name VARCHAR(100),
    gender VARCHAR(20),
    date_of_birth DATE,
    contact_number VARCHAR(30),
    address TEXT,
    registration_date DATE,
    insurance_provider VARCHAR(150),
    insurance_number VARCHAR(50),
    email VARCHAR(255)
);

-- 2. DOCTORS
CREATE TABLE IF NOT EXISTS core.doctors (
    doctor_id VARCHAR(20) PRIMARY KEY,
    first_name VARCHAR(100),
    last_name VARCHAR(100),
    specialization VARCHAR(150),
    phone_number VARCHAR(30),
    years_experience INTEGER
        CHECK (years_experience >= 0),
    hospital_branch VARCHAR(150),
    email VARCHAR(255)
);

-- 3. APPOINTMENTS
CREATE TABLE IF NOT EXISTS core.appointments (
    appointment_id VARCHAR(20) PRIMARY KEY,
    patient_id VARCHAR(20) NOT NULL,
    doctor_id VARCHAR(20) NOT NULL,
    appointment_date DATE,
    appointment_time TIME,
    reason_for_visit TEXT,
    status VARCHAR(30),

    CONSTRAINT fk_appointment_patient
        FOREIGN KEY (patient_id)
        REFERENCES core.patients(patient_id),

    CONSTRAINT fk_appointment_doctor
        FOREIGN KEY (doctor_id)
        REFERENCES core.doctors(doctor_id)
);

-- 4. TREATMENTS
CREATE TABLE IF NOT EXISTS core.treatments (
    treatment_id VARCHAR(20) PRIMARY KEY,
    appointment_id VARCHAR(20) NOT NULL,
    treatment_type VARCHAR(150),
    description TEXT,
    cost NUMERIC(12,2)
        CHECK (cost >= 0),
    treatment_date DATE,

    CONSTRAINT fk_treatment_appointment
        FOREIGN KEY (appointment_id)
        REFERENCES core.appointments(appointment_id)
);

-- 5. BILLING
CREATE TABLE IF NOT EXISTS core.billing (
    bill_id VARCHAR(20) PRIMARY KEY,
    patient_id VARCHAR(20) NOT NULL,
    treatment_id VARCHAR(20) NOT NULL,
    bill_date DATE,
    amount NUMERIC(12,2)
        CHECK (amount >= 0),
    payment_method VARCHAR(100),
    payment_status VARCHAR(30),

    CONSTRAINT fk_billing_patient
        FOREIGN KEY (patient_id)
        REFERENCES core.patients(patient_id),

    CONSTRAINT fk_billing_treatment
        FOREIGN KEY (treatment_id)
        REFERENCES core.treatments(treatment_id)
);

COMMIT;
