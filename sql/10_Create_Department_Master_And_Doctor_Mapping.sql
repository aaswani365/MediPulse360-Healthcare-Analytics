
-- ============================================================
-- Project : MediPulse 360
-- Script  : 10_Create_Department_Master_And_Doctor_Mapping.sql
-- Purpose : Create department master and map original doctors
-- ============================================================

BEGIN;

-- 01. Create 12 departments
-- Assumes department_id accepts VARCHAR identifiers.

INSERT INTO core.departments
    (department_id, department_name)
VALUES
    ('DEP001', 'Dermatology'),
    ('DEP002', 'Oncology'),
    ('DEP003', 'Pediatrics'),
    ('DEP004', 'Cardiology'),
    ('DEP005', 'Neurology'),
    ('DEP006', 'Orthopedics'),
    ('DEP007', 'General Medicine'),
    ('DEP008', 'ENT'),
    ('DEP009', 'Gastroenterology'),
    ('DEP010', 'Pulmonology'),
    ('DEP011', 'Nephrology'),
    ('DEP012', 'Endocrinology')
ON CONFLICT (department_id) DO NOTHING;

-- 02. Map original doctors to departments
-- Uses actual doctor specialization, not assumed IDs.

INSERT INTO core.doctor_departments (
    doctor_id,
    department_id,
    is_primary,
    assigned_from
)
SELECT
    d.doctor_id,
    dep.department_id,
    TRUE,
    NULL
FROM core.doctors d
JOIN core.departments dep
    ON LOWER(TRIM(d.specialization))
     = LOWER(TRIM(dep.department_name))
JOIN audit.record_provenance p
    ON p.entity_name = 'doctors'
   AND p.record_id = d.doctor_id
   AND p.source_type = 'Original'
ON CONFLICT (doctor_id, department_id) DO NOTHING;

COMMIT;

-- 03. Verify department records
SELECT
    department_id,
    department_name
FROM core.departments
ORDER BY department_id;

-- 04. Verify original doctor mapping
SELECT
    dep.department_name,
    COUNT(dd.doctor_id) AS mapped_doctors
FROM core.departments dep
LEFT JOIN core.doctor_departments dd
    ON dep.department_id = dd.department_id
GROUP BY dep.department_id, dep.department_name
ORDER BY dep.department_id;

-- 05. Identify original doctors without mapping
SELECT
    d.doctor_id,
    d.specialization
FROM core.doctors d
JOIN audit.record_provenance p
    ON p.entity_name = 'doctors'
   AND p.record_id = d.doctor_id
   AND p.source_type = 'Original'
LEFT JOIN core.doctor_departments dd
    ON dd.doctor_id = d.doctor_id
WHERE dd.doctor_id IS NULL;
