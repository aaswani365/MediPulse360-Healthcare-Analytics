-- Run only AFTER importing all five CSV files into raw tables.
SELECT 'patients' AS table_name, COUNT(*) AS row_count FROM raw.patients
UNION ALL SELECT 'doctors', COUNT(*) FROM raw.doctors
UNION ALL SELECT 'appointments', COUNT(*) FROM raw.appointments
UNION ALL SELECT 'treatments', COUNT(*) FROM raw.treatments
UNION ALL SELECT 'billing', COUNT(*) FROM raw.billing;

-- Primary identifier uniqueness checks (expected: 0 for all)
SELECT 'patients' AS table_name, COUNT(*) - COUNT(DISTINCT patient_id) AS duplicate_ids FROM raw.patients
UNION ALL SELECT 'doctors', COUNT(*) - COUNT(DISTINCT doctor_id) FROM raw.doctors
UNION ALL SELECT 'appointments', COUNT(*) - COUNT(DISTINCT appointment_id) FROM raw.appointments
UNION ALL SELECT 'treatments', COUNT(*) - COUNT(DISTINCT treatment_id) FROM raw.treatments
UNION ALL SELECT 'billing', COUNT(*) - COUNT(DISTINCT bill_id) FROM raw.billing;

-- Orphan reference checks (expected: 0; exceptions would require review)
SELECT 'appointments->patients' AS relationship, COUNT(*) AS orphan_rows
FROM raw.appointments a LEFT JOIN raw.patients p ON a.patient_id=p.patient_id WHERE p.patient_id IS NULL
UNION ALL SELECT 'appointments->doctors', COUNT(*)
FROM raw.appointments a LEFT JOIN raw.doctors d ON a.doctor_id=d.doctor_id WHERE d.doctor_id IS NULL
UNION ALL SELECT 'treatments->appointments', COUNT(*)
FROM raw.treatments t LEFT JOIN raw.appointments a ON t.appointment_id=a.appointment_id WHERE a.appointment_id IS NULL
UNION ALL SELECT 'billing->treatments', COUNT(*)
FROM raw.billing b LEFT JOIN raw.treatments t ON b.treatment_id=t.treatment_id WHERE t.treatment_id IS NULL
UNION ALL SELECT 'billing->patients', COUNT(*)
FROM raw.billing b LEFT JOIN raw.patients p ON b.patient_id=p.patient_id WHERE p.patient_id IS NULL;

-- Business-rule exception investigation: treatments on non-completed appointments.
SELECT a.status, COUNT(*) AS treatment_count
FROM raw.treatments t JOIN raw.appointments a ON t.appointment_id=a.appointment_id
GROUP BY a.status ORDER BY a.status;


SELECT
    payment_status,
    COUNT(*) AS total_bills,
    ROUND(
        SUM(amount::NUMERIC),
        2
    ) AS total_amount
FROM raw.billing
GROUP BY payment_status
ORDER BY payment_status;


SELECT
    table_name,
    ordinal_position,
    column_name,
    data_type
FROM information_schema.columns
WHERE table_schema = 'raw'
  AND table_name IN (
      'patients',
      'doctors',
      'appointments',
      'treatments',
      'billing'
  )
ORDER BY table_name, ordinal_position;