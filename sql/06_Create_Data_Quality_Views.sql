-- ============================================================
-- Project : MediPulse 360
-- Script  : 06_Create_Data_Quality_Views.sql
-- Purpose : Monitor treatment business-rule exceptions
-- ============================================================

CREATE OR REPLACE VIEW analytics.vw_treatment_exceptions AS
SELECT
    t.treatment_id,
    t.appointment_id,
    a.patient_id,
    a.doctor_id,
    a.appointment_date,
    a.status AS appointment_status,
    t.treatment_type,
    t.treatment_date,
    t.cost,
    'TREATMENT_ON_NON_COMPLETED_APPOINTMENT'
        AS exception_type
FROM core.treatments AS t
JOIN core.appointments AS a
    ON t.appointment_id = a.appointment_id
WHERE a.status IS DISTINCT FROM 'Completed';