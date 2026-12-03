-- ============================================================================
-- MediPulse 360 | Script 18 | Independent Analytics KPI Validation
-- Database: medipulse360_db | Prerequisite: Script 17 (10 analytics views)
-- READ ONLY: no INSERT/UPDATE/DELETE/DDL. Execute entire file in psql or pgAdmin.
-- Synthetic data is illustrative; this is not a clinical outcomes audit.
-- ============================================================================
BEGIN READ ONLY;
DO $$ BEGIN
  IF current_database() <> 'medipulse360_db' THEN
    RAISE EXCEPTION 'Wrong database: %', current_database();
  END IF;
END $$;

-- SECTION 01: Independent KPI scorecard. Every row should show PASS.
-- Each check compares a reporting view against its core-table source, or
-- checks an invariant independently of the view's calculation.
WITH checks AS (
 SELECT '01 appointment count' AS check_name,
   (SELECT COUNT(*)::numeric FROM analytics.vw_appointments) actual,
   (SELECT COUNT(*)::numeric FROM core.appointments) expected
 UNION ALL SELECT '02 completed appointments',
   (SELECT COUNT(*)::numeric FROM analytics.vw_appointments WHERE appointment_status='Completed'),
   (SELECT COUNT(*)::numeric FROM core.appointments WHERE status='Completed')
 UNION ALL SELECT '03 cancelled appointments',
   (SELECT COUNT(*)::numeric FROM analytics.vw_appointments WHERE appointment_status='Cancelled'),
   (SELECT COUNT(*)::numeric FROM core.appointments WHERE status='Cancelled')
 UNION ALL SELECT '04 no-show appointments',
   (SELECT COUNT(*)::numeric FROM analytics.vw_appointments WHERE appointment_status='No-show'),
   (SELECT COUNT(*)::numeric FROM core.appointments WHERE status='No-show')
 UNION ALL SELECT '05 scheduled appointments',
   (SELECT COUNT(*)::numeric FROM analytics.vw_appointments WHERE appointment_status='Scheduled'),
   (SELECT COUNT(*)::numeric FROM core.appointments WHERE status='Scheduled')
 UNION ALL SELECT '06 appointment flags agree with status',
   (SELECT COUNT(*)::numeric FROM analytics.vw_appointments
      WHERE is_completed <> CASE WHEN appointment_status='Completed' THEN 1 ELSE 0 END
         OR is_cancelled <> CASE WHEN appointment_status='Cancelled' THEN 1 ELSE 0 END
         OR is_no_show <> CASE WHEN appointment_status='No-show' THEN 1 ELSE 0 END), 0
 UNION ALL SELECT '07 appointment primary-department join preserves grain',
   (SELECT COUNT(*)::numeric-COUNT(DISTINCT appointment_id)::numeric FROM analytics.vw_appointments),0
 UNION ALL SELECT '08 daily appointment counts',
   (SELECT COALESCE(SUM(total_appointments),0)::numeric FROM analytics.vw_daily_appointments),
   (SELECT COUNT(*)::numeric FROM core.appointments)
 UNION ALL SELECT '09 daily completed counts',
   (SELECT COALESCE(SUM(completed_appointments),0)::numeric FROM analytics.vw_daily_appointments),
   (SELECT COUNT(*)::numeric FROM core.appointments WHERE status='Completed')
 UNION ALL SELECT '10 daily no-show counts',
   (SELECT COALESCE(SUM(no_show_appointments),0)::numeric FROM analytics.vw_daily_appointments),
   (SELECT COUNT(*)::numeric FROM core.appointments WHERE status='No-show')
 UNION ALL SELECT '11 treatments total cost',
   (SELECT COALESCE(SUM(treatment_cost),0)::numeric FROM analytics.vw_treatments),
   (SELECT COALESCE(SUM(cost),0)::numeric FROM core.treatments)
 UNION ALL SELECT '12 billing total billed',
   (SELECT COALESCE(SUM(billed_amount),0)::numeric FROM analytics.vw_billing),
   (SELECT COALESCE(SUM(amount),0)::numeric FROM core.billing)
 UNION ALL SELECT '13 billing view unique bills',
   (SELECT COUNT(*)::numeric-COUNT(DISTINCT bill_id)::numeric FROM analytics.vw_billing),0
 UNION ALL SELECT '14 payment-by-bill unique bills',
   (SELECT COUNT(*)::numeric-COUNT(DISTINCT bill_id)::numeric FROM analytics.vw_payment_by_bill),0
 UNION ALL SELECT '15 transaction attempts',
   (SELECT COALESCE(SUM(payment_attempt_count),0)::numeric FROM analytics.vw_payment_by_bill),
   (SELECT COUNT(*)::numeric FROM core.payment_transactions)
 UNION ALL SELECT '16 successful cash collected',
   (SELECT COALESCE(SUM(collected_amount),0)::numeric FROM analytics.vw_billing),
   (SELECT COALESCE(SUM(transaction_amount),0)::numeric FROM core.payment_transactions WHERE transaction_status='Successful')
 UNION ALL SELECT '17 pending attempt amount',
   (SELECT COALESCE(SUM(pending_attempt_amount),0)::numeric FROM analytics.vw_billing),
   (SELECT COALESCE(SUM(transaction_amount),0)::numeric FROM core.payment_transactions WHERE transaction_status='Pending')
 UNION ALL SELECT '18 failed attempt amount',
   (SELECT COALESCE(SUM(failed_attempt_amount),0)::numeric FROM analytics.vw_billing),
   (SELECT COALESCE(SUM(transaction_amount),0)::numeric FROM core.payment_transactions WHERE transaction_status='Failed')
 UNION ALL SELECT '19 daily billed amount',
   (SELECT COALESCE(SUM(billed_amount),0)::numeric FROM analytics.vw_daily_finance),
   (SELECT COALESCE(SUM(amount),0)::numeric FROM core.billing)
 UNION ALL SELECT '20 daily recorded collections',
   (SELECT COALESCE(SUM(recorded_collections),0)::numeric FROM analytics.vw_daily_finance),
   (SELECT COALESCE(SUM(transaction_amount),0)::numeric FROM core.payment_transactions WHERE transaction_status='Successful')
 UNION ALL SELECT '21 payment-covered bills',
   (SELECT COUNT(*)::numeric FROM analytics.vw_billing WHERE has_transaction_history),
   (SELECT COUNT(DISTINCT bill_id)::numeric FROM core.payment_transactions)
 UNION ALL SELECT '22 uncovered bills outstanding is NULL',
   (SELECT COUNT(*)::numeric FROM analytics.vw_billing WHERE NOT has_transaction_history AND outstanding_amount IS NOT NULL),0
 UNION ALL SELECT '23 covered outstanding arithmetic',
   (SELECT COUNT(*)::numeric FROM analytics.vw_billing
      WHERE has_transaction_history AND outstanding_amount IS DISTINCT FROM (billed_amount-collected_amount)),0
 UNION ALL SELECT '24 feedback row count',
   (SELECT COUNT(*)::numeric FROM analytics.vw_patient_feedback),
   (SELECT COUNT(*)::numeric FROM core.patient_feedback)
 UNION ALL SELECT '25 feedback average rating',
   (SELECT ROUND(AVG(rating)::numeric,6) FROM analytics.vw_patient_feedback),
   (SELECT ROUND(AVG(rating)::numeric,6) FROM core.patient_feedback)
 UNION ALL SELECT '26 schedules row count',
   (SELECT COUNT(*)::numeric FROM analytics.vw_doctor_schedules),
   (SELECT COUNT(*)::numeric FROM core.doctor_schedules)
 UNION ALL SELECT '27 patient row count',
   (SELECT COUNT(*)::numeric FROM analytics.vw_patients),
   (SELECT COUNT(*)::numeric FROM core.patients)
 UNION ALL SELECT '28 original appointments',
   (SELECT COUNT(*)::numeric FROM analytics.vw_appointments WHERE source_type='Original'),
   (SELECT COUNT(*)::numeric FROM audit.record_provenance WHERE entity_name='appointments' AND source_type='Original')
 UNION ALL SELECT '29 synthetic appointments',
   (SELECT COUNT(*)::numeric FROM analytics.vw_appointments WHERE source_type='Synthetic'),
   (SELECT COUNT(*)::numeric FROM audit.record_provenance WHERE entity_name='appointments' AND source_type='Synthetic')
 UNION ALL SELECT '30 original bills without transaction history',
   (SELECT COUNT(*)::numeric FROM analytics.vw_billing WHERE source_type='Original' AND NOT has_transaction_history),200
 UNION ALL SELECT '31 daily appointment group consistency',
   (SELECT COUNT(*)::numeric FROM (
     SELECT v.appointment_date,v.source_type FROM analytics.vw_daily_appointments v
     FULL JOIN (SELECT appointment_date,source_type,COUNT(*) n,
        COUNT(*) FILTER(WHERE appointment_status='Completed') c,
        COUNT(*) FILTER(WHERE appointment_status='Cancelled') x,
        COUNT(*) FILTER(WHERE appointment_status='No-show') ns,
        COUNT(*) FILTER(WHERE appointment_status='Scheduled') s
        FROM analytics.vw_appointments GROUP BY 1,2) a USING(appointment_date,source_type)
     WHERE v.appointment_date IS NULL OR a.appointment_date IS NULL
        OR v.total_appointments IS DISTINCT FROM a.n
        OR v.completed_appointments IS DISTINCT FROM a.c
        OR v.cancelled_appointments IS DISTINCT FROM a.x
        OR v.no_show_appointments IS DISTINCT FROM a.ns
        OR v.scheduled_appointments IS DISTINCT FROM a.s
        OR v.completion_rate_pct IS DISTINCT FROM ROUND(100.0*a.c/NULLIF(a.n,0),2)
        OR v.no_show_rate_pct IS DISTINCT FROM ROUND(100.0*a.ns/NULLIF(a.n,0),2)
   ) bad),0
 UNION ALL SELECT '32 daily finance group consistency',
   (SELECT COUNT(*)::numeric FROM (
      SELECT COALESCE(v.bill_date,b.bill_date) dt FROM analytics.vw_daily_finance v
      FULL JOIN (SELECT bill_date,source_type,COUNT(*) n,SUM(billed_amount) amt,
         SUM(collected_amount) collected,COUNT(*) FILTER(WHERE has_transaction_history) covered,
         SUM(outstanding_amount) outstanding,
         ROUND(100.0*SUM(collected_amount)/NULLIF(SUM(billed_amount),0),2) rate
         FROM analytics.vw_billing GROUP BY 1,2) b USING(bill_date,source_type)
      WHERE v.bill_date IS NULL OR b.bill_date IS NULL
         OR v.bill_count IS DISTINCT FROM b.n
         OR v.billed_amount IS DISTINCT FROM b.amt
         OR v.recorded_collections IS DISTINCT FROM b.collected
         OR v.covered_bill_count IS DISTINCT FROM b.covered
         OR v.outstanding_on_covered_bills IS DISTINCT FROM b.outstanding
         OR v.recorded_collection_rate_pct IS DISTINCT FROM b.rate
   ) bad),0
)
SELECT check_name,actual,expected,
       CASE WHEN actual IS NOT DISTINCT FROM expected THEN 'PASS' ELSE 'FAIL' END status
FROM checks ORDER BY check_name;

-- SECTION 02: KPI values for the project baseline (not a pass/fail test).
SELECT COUNT(*) AS total_appointments,
 COUNT(*) FILTER(WHERE status='Completed') AS completed,
 COUNT(*) FILTER(WHERE status='Cancelled') AS cancelled,
 COUNT(*) FILTER(WHERE status='No-show') AS no_show,
 COUNT(*) FILTER(WHERE status='Scheduled') AS scheduled,
 ROUND(100.0*COUNT(*) FILTER(WHERE status='Completed')/NULLIF(COUNT(*),0),2) AS completion_rate_pct,
 ROUND(100.0*COUNT(*) FILTER(WHERE status='Cancelled')/NULLIF(COUNT(*),0),2) AS cancellation_rate_pct,
 ROUND(100.0*COUNT(*) FILTER(WHERE status='No-show')/NULLIF(COUNT(*),0),2) AS no_show_rate_pct
FROM core.appointments;

-- SECTION 03: Finance, independently from core transactions; note that the
-- 200 original bills have no transaction history. Recorded collections are
-- not a complete historical cash-receipts measure for those original bills.
SELECT (SELECT COUNT(*) FROM core.billing) AS bills_all,
 (SELECT SUM(amount) FROM core.billing)::numeric(18,2) AS billed_all,
 (SELECT COUNT(*) FROM core.billing b WHERE EXISTS
    (SELECT 1 FROM core.payment_transactions p WHERE p.bill_id=b.bill_id)) AS covered_bills,
 (SELECT SUM(b.amount) FROM core.billing b WHERE EXISTS
    (SELECT 1 FROM core.payment_transactions p WHERE p.bill_id=b.bill_id))::numeric(18,2) AS billed_covered,
 (SELECT SUM(transaction_amount) FROM core.payment_transactions WHERE transaction_status='Successful')::numeric(18,2) AS successful_collections,
 (SELECT SUM(transaction_amount) FROM core.payment_transactions WHERE transaction_status='Pending')::numeric(18,2) AS pending_attempts,
 (SELECT SUM(transaction_amount) FROM core.payment_transactions WHERE transaction_status='Failed')::numeric(18,2) AS failed_attempts,
 ROUND(100.0*(SELECT SUM(transaction_amount) FROM core.payment_transactions WHERE transaction_status='Successful') /
 NULLIF((SELECT SUM(b.amount) FROM core.billing b WHERE EXISTS
    (SELECT 1 FROM core.payment_transactions p WHERE p.bill_id=b.bill_id)),0),2) AS covered_collection_rate_pct;

-- SECTION 04: Payment status distribution.
SELECT transaction_status,COUNT(*) AS attempts,
       SUM(transaction_amount)::numeric(18,2) AS recorded_amount
FROM core.payment_transactions GROUP BY transaction_status ORDER BY transaction_status;

-- SECTION 05: Department-level appointment counts; note that department is
-- derived from each doctor's current primary department, not historical assignment.
SELECT COALESCE(department_name,'Unassigned') AS department_name,
       COUNT(*) AS appointments,
       COUNT(*) FILTER(WHERE appointment_status='Completed') AS completed,
       COUNT(*) FILTER(WHERE appointment_status='No-show') AS no_show
FROM analytics.vw_appointments GROUP BY 1 ORDER BY appointments DESC,department_name;

-- SECTION 06: Doctor-level appointment counts; first 15 only for inspection.
SELECT doctor_id,doctor_name,COUNT(*) AS appointments,
       COUNT(*) FILTER(WHERE appointment_status='Completed') AS completed
FROM analytics.vw_appointments GROUP BY doctor_id,doctor_name
ORDER BY appointments DESC,doctor_id LIMIT 15;

-- SECTION 07: Patient feedback summary. Ratings are feedback, not clinical outcomes.
SELECT COUNT(*) AS feedback_records,ROUND(AVG(rating)::numeric,2) AS avg_rating,
       COUNT(*) FILTER(WHERE rating>=4) AS positive_ratings,
       ROUND(100.0*COUNT(*) FILTER(WHERE rating>=4)/NULLIF(COUNT(*),0),2) AS positive_rating_pct
FROM core.patient_feedback;

-- SECTION 08: Report any failures separately, if Section 01 showed FAIL.
-- The validation itself is read-only and does not write audit records.
COMMIT;
