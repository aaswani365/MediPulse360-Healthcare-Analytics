-- MediPulse 360
-- 11_Register_Department_Provenance.sql

BEGIN;

INSERT INTO audit.record_provenance
    (entity_name, record_id, source_type)
SELECT
    'departments',
    department_id::TEXT,
    'Synthetic'
FROM core.departments
ON CONFLICT (entity_name, record_id) DO NOTHING;

INSERT INTO audit.record_provenance
    (entity_name, record_id, source_type)
SELECT
    'doctor_departments',
    doctor_id || '|' || department_id::TEXT,
    'Synthetic'
FROM core.doctor_departments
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