-- ============================================================
-- MediPulse 360 | 07_Create_Expanded_Core_Model.sql
-- PostgreSQL 18 | Run against medipulse360_db
-- DDL only: does not modify the original 660 records.
-- ============================================================
BEGIN;

CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS audit;

-- Department reference table. Specializations remain unchanged in core.doctors.
CREATE TABLE IF NOT EXISTS core.departments (
    department_id VARCHAR(20) PRIMARY KEY,
    department_name VARCHAR(150) NOT NULL UNIQUE,
    department_category VARCHAR(100),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Explicit doctor-to-department mapping supports multiple assignments.
CREATE TABLE IF NOT EXISTS core.doctor_departments (
    doctor_id VARCHAR(20) NOT NULL REFERENCES core.doctors(doctor_id),
    department_id VARCHAR(20) NOT NULL REFERENCES core.departments(department_id),
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    assigned_from DATE,
    assigned_until DATE,
    PRIMARY KEY (doctor_id, department_id),
    CONSTRAINT ck_doctor_department_dates CHECK (
        assigned_until IS NULL OR assigned_from IS NULL OR assigned_until >= assigned_from
    )
);

-- A schedule is a planned availability interval, not a booked appointment.
CREATE TABLE IF NOT EXISTS core.doctor_schedules (
    schedule_id VARCHAR(30) PRIMARY KEY,
    doctor_id VARCHAR(20) NOT NULL REFERENCES core.doctors(doctor_id),
    department_id VARCHAR(20) REFERENCES core.departments(department_id),
    schedule_date DATE NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    slot_minutes INTEGER NOT NULL DEFAULT 30,
    schedule_status VARCHAR(20) NOT NULL DEFAULT 'Available',
    source_type VARCHAR(20) NOT NULL DEFAULT 'Synthetic',
    CONSTRAINT ck_schedule_time CHECK (end_time > start_time),
    CONSTRAINT ck_schedule_slot CHECK (slot_minutes BETWEEN 5 AND 240),
    CONSTRAINT ck_schedule_status CHECK (schedule_status IN ('Available','Unavailable','Leave','Cancelled')),
    CONSTRAINT ck_schedule_source CHECK (source_type IN ('Original','Synthetic'))
);

-- Multiple payment attempts may be associated with one original bill.
CREATE TABLE IF NOT EXISTS core.payment_transactions (
    transaction_id VARCHAR(40) PRIMARY KEY,
    bill_id VARCHAR(20) NOT NULL REFERENCES core.billing(bill_id),
    transaction_at TIMESTAMPTZ NOT NULL,
    transaction_amount NUMERIC(12,2) NOT NULL,
    payment_method VARCHAR(100),
    transaction_status VARCHAR(20) NOT NULL,
    gateway_reference VARCHAR(100),
    failure_reason TEXT,
    source_type VARCHAR(20) NOT NULL DEFAULT 'Synthetic',
    CONSTRAINT ck_transaction_amount CHECK (transaction_amount >= 0),
    CONSTRAINT ck_transaction_status CHECK (transaction_status IN ('Successful','Failed','Pending','Refunded')),
    CONSTRAINT ck_transaction_source CHECK (source_type IN ('Original','Synthetic'))
);

-- Feedback is optional; an appointment can have no feedback or multiple entries.
CREATE TABLE IF NOT EXISTS core.patient_feedback (
    feedback_id VARCHAR(30) PRIMARY KEY,
    appointment_id VARCHAR(20) NOT NULL REFERENCES core.appointments(appointment_id),
    patient_id VARCHAR(20) NOT NULL REFERENCES core.patients(patient_id),
    rating SMALLINT NOT NULL,
    feedback_category VARCHAR(100),
    comments TEXT,
    submitted_at TIMESTAMPTZ NOT NULL,
    source_type VARCHAR(20) NOT NULL DEFAULT 'Synthetic',
    CONSTRAINT ck_feedback_rating CHECK (rating BETWEEN 1 AND 5),
    CONSTRAINT ck_feedback_source CHECK (source_type IN ('Original','Synthetic'))
);

-- Registry records provenance without altering original source tables.
-- Future generation scripts must populate this for synthetic and original IDs.
CREATE TABLE IF NOT EXISTS audit.record_provenance (
    entity_name VARCHAR(40) NOT NULL,
    record_id VARCHAR(40) NOT NULL,
    source_type VARCHAR(20) NOT NULL,
    source_dataset VARCHAR(255),
    generation_batch_id VARCHAR(60),
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (entity_name, record_id),
    CONSTRAINT ck_provenance_source CHECK (source_type IN ('Original','Synthetic')),
    CONSTRAINT ck_provenance_entity CHECK (entity_name IN (
        'patients','doctors','appointments','treatments','billing',
        'departments','doctor_departments','doctor_schedules',
        'payment_transactions','patient_feedback'
    ))
);

-- Execution metadata for future Python ETL workflows.
CREATE TABLE IF NOT EXISTS audit.etl_runs (
    run_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pipeline_name VARCHAR(150) NOT NULL,
    batch_id VARCHAR(60),
    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMPTZ,
    run_status VARCHAR(20) NOT NULL DEFAULT 'Running',
    rows_read BIGINT NOT NULL DEFAULT 0,
    rows_inserted BIGINT NOT NULL DEFAULT 0,
    rows_rejected BIGINT NOT NULL DEFAULT 0,
    error_message TEXT,
    CONSTRAINT ck_etl_status CHECK (run_status IN ('Running','Succeeded','Failed','Partial')),
    CONSTRAINT ck_etl_counts CHECK (rows_read >= 0 AND rows_inserted >= 0 AND rows_rejected >= 0),
    CONSTRAINT ck_etl_time CHECK (finished_at IS NULL OR finished_at >= started_at)
);

CREATE TABLE IF NOT EXISTS audit.data_quality_results (
    quality_result_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id BIGINT REFERENCES audit.etl_runs(run_id),
    check_name VARCHAR(150) NOT NULL,
    entity_name VARCHAR(60) NOT NULL,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    records_checked BIGINT NOT NULL DEFAULT 0,
    exception_count BIGINT NOT NULL DEFAULT 0,
    check_status VARCHAR(20) NOT NULL,
    details TEXT,
    CONSTRAINT ck_quality_counts CHECK (
        records_checked >= 0 AND exception_count >= 0
    ),
    CONSTRAINT ck_quality_status CHECK (check_status IN ('Passed','Warning','Failed'))
);

-- Indexes for common reporting and ETL access paths.
CREATE INDEX IF NOT EXISTS idx_doctor_schedules_doctor_date
    ON core.doctor_schedules (doctor_id, schedule_date);
CREATE INDEX IF NOT EXISTS idx_doctor_schedules_department_date
    ON core.doctor_schedules (department_id, schedule_date);
CREATE INDEX IF NOT EXISTS idx_payment_transactions_bill_time
    ON core.payment_transactions (bill_id, transaction_at);
CREATE INDEX IF NOT EXISTS idx_patient_feedback_appointment
    ON core.patient_feedback (appointment_id);
CREATE INDEX IF NOT EXISTS idx_patient_feedback_patient
    ON core.patient_feedback (patient_id);
CREATE INDEX IF NOT EXISTS idx_provenance_batch
    ON audit.record_provenance (generation_batch_id);
CREATE INDEX IF NOT EXISTS idx_etl_runs_pipeline_started
    ON audit.etl_runs (pipeline_name, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_dq_results_check_time
    ON audit.data_quality_results (check_name, checked_at DESC);

COMMIT;

-- Verification: expect 5 new core tables (including doctor_departments)
-- and 3 new audit tables (including record_provenance).
SELECT table_schema, table_name
FROM information_schema.tables
WHERE (table_schema = 'core' AND table_name IN (
    'departments','doctor_departments','doctor_schedules',
    'payment_transactions','patient_feedback'
)) OR (table_schema = 'audit' AND table_name IN (
    'record_provenance','etl_runs','data_quality_results'
))
ORDER BY table_schema, table_name;
