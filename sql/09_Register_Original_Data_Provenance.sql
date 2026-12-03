
-- ============================================================
-- Project : MediPulse 360
-- Script  : 09_Register_Original_Data_Provenance.sql
-- Purpose : Register 660 original Kaggle records
-- ============================================================

BEGIN;

INSERT INTO audit.record_provenance
    (entity_name, record_id, source_type)
SELECT 'patients', patient_id, 'Original'
FROM core.patients
ON CONFLICT (entity_name, record_id) DO NOTHING;

INSERT INTO audit.record_provenance
    (entity_name, record_id, source_type)
SELECT 'doctors', doctor_id, 'Original'
FROM core.doctors
ON CONFLICT (entity_name, record_id) DO NOTHING;

INSERT INTO audit.record_provenance
    (entity_name, record_id, source_type)
SELECT 'appointments', appointment_id, 'Original'
FROM core.appointments
ON CONFLICT (entity_name, record_id) DO NOTHING;

INSERT INTO audit.record_provenance
    (entity_name, record_id, source_type)
SELECT 'treatments', treatment_id, 'Original'
FROM core.treatments
ON CONFLICT (entity_name, record_id) DO NOTHING;

INSERT INTO audit.record_provenance
    (entity_name, record_id, source_type)
SELECT 'billing', bill_id, 'Original'
FROM core.billing
ON CONFLICT (entity_name, record_id) DO NOTHING;

COMMIT;

-- Verification
SELECT
    entity_name,
    source_type,
    COUNT(*) AS total_records
FROM audit.record_provenance
GROUP BY entity_name, source_type
ORDER BY entity_name, source_type;
