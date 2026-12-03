-- ============================================================
-- Project : MediPulse 360
-- Step    : 12A - Inspect Core Table Structure
-- Purpose : Prepare Python synthetic data generator
-- ============================================================

SELECT
    table_name,
    ordinal_position,
    column_name,
    data_type,
    character_maximum_length,
    numeric_precision,
    numeric_scale,
    is_nullable,
    column_default
FROM information_schema.columns
WHERE table_schema = 'core'
  AND table_name IN (
      'patients',
      'doctors',
      'appointments',
      'treatments',
      'billing',
      'departments',
      'doctor_departments',
      'doctor_schedules',
      'payment_transactions',
      'patient_feedback'
  )
ORDER BY table_name, ordinal_position;