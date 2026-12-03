-- ============================================================
-- MediPulse 360 | 05_Validate_Core_Data.sql
-- Cross-table billing-to-patient consistency
-- ============================================================

SELECT
    COUNT(*) AS total_bills,
    COUNT(*) FILTER (
        WHERE b.patient_id = a.patient_id
    ) AS matching_patient_records,
    COUNT(*) FILTER (
        WHERE b.patient_id IS DISTINCT FROM a.patient_id
    ) AS mismatched_patient_records
FROM core.billing AS b
JOIN core.treatments AS t
    ON b.treatment_id = t.treatment_id
JOIN core.appointments AS a
    ON t.appointment_id = a.appointment_id;