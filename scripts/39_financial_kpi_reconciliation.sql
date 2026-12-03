-- MediPulse360 V2 | Step 39: Financial KPI Reconciliation
-- Read-only. Date scope: 2024-01-01 through 2026-12-31 inclusive.
-- Compare results to Power BI with date, department, doctor and gender filters cleared.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

-- 01: Reporting fact grain and financial totals by BILL DATE.
SELECT '01_BILL_DATE_SUMMARY' AS section,
       COUNT(*) AS bill_count,
       ROUND(SUM(billed_amount),2) AS total_billed_inr,
       ROUND(SUM(collected_amount),2) AS successful_collection_inr,
       ROUND(100.0 * SUM(collected_amount)/NULLIF(SUM(billed_amount),0),2) AS collection_rate_pct,
       ROUND(SUM(failed_attempt_amount),2) AS failed_payment_amount_inr,
       COUNT(*) FILTER (WHERE has_transaction_history IS FALSE) AS bills_without_transactions
FROM analytics.pbi_fact_billing
WHERE bill_date >= DATE '2024-01-01' AND bill_date < DATE '2027-01-01';

-- 02: Annual financial reconciliation by BILL DATE.
SELECT '02_BILL_DATE_BY_YEAR' AS section,
       EXTRACT(YEAR FROM bill_date)::int AS year,
       COUNT(*) AS bill_count,
       ROUND(SUM(billed_amount),2) AS total_billed_inr,
       ROUND(SUM(collected_amount),2) AS successful_collection_inr,
       ROUND(100.0*SUM(collected_amount)/NULLIF(SUM(billed_amount),0),2) AS collection_rate_pct,
       ROUND(SUM(failed_attempt_amount),2) AS failed_payment_amount_inr
FROM analytics.pbi_fact_billing
WHERE bill_date >= DATE '2024-01-01' AND bill_date < DATE '2027-01-01'
GROUP BY 2 ORDER BY 2;

-- 03: Transaction-based totals by TRANSACTION DATE (may differ from bill-date reporting).
SELECT '03_TRANSACTION_DATE_SUMMARY' AS section,
       COUNT(*) AS transaction_count,
       COUNT(*) FILTER (WHERE transaction_status='Successful') AS successful_count,
       COUNT(*) FILTER (WHERE transaction_status='Failed') AS failed_count,
       COUNT(*) FILTER (WHERE transaction_status='Pending') AS pending_count,
       ROUND(SUM(successful_collection),2) AS successful_collection_inr,
       ROUND(SUM(transaction_amount) FILTER (WHERE transaction_status='Failed'),2) AS failed_payment_amount_inr
FROM analytics.pbi_fact_payment_transactions
WHERE transaction_date >= DATE '2024-01-01' AND transaction_date < DATE '2027-01-01';

-- 04: Transaction status distribution by TRANSACTION DATE.
SELECT '04_TRANSACTION_STATUS_BY_YEAR' AS section,
       EXTRACT(YEAR FROM transaction_date)::int AS year,
       transaction_status,
       COUNT(*) AS attempts,
       ROUND(SUM(transaction_amount),2) AS attempted_amount_inr,
       ROUND(SUM(successful_collection),2) AS successful_collection_inr
FROM analytics.pbi_fact_payment_transactions
WHERE transaction_date >= DATE '2024-01-01' AND transaction_date < DATE '2027-01-01'
GROUP BY 2,3 ORDER BY 2,3;

-- 05: Reconcile bill-level aggregation with individual transactions by BILL DATE.
WITH bills AS (
 SELECT COALESCE(SUM(collected_amount),0) AS collected,
        COALESCE(SUM(failed_attempt_amount),0) AS failed
 FROM analytics.pbi_fact_billing
 WHERE bill_date >= DATE '2024-01-01' AND bill_date < DATE '2027-01-01'
), tx AS (
 SELECT COALESCE(SUM(successful_collection),0) AS collected,
        COALESCE(SUM(transaction_amount) FILTER (WHERE transaction_status='Failed'),0) AS failed
 FROM analytics.pbi_fact_payment_transactions
 WHERE bill_date >= DATE '2024-01-01' AND bill_date < DATE '2027-01-01'
)
SELECT '05_BILL_VS_TX_RECONCILIATION' AS section,
       ROUND(bills.collected,2) AS bill_collected,
       ROUND(tx.collected,2) AS transaction_collected,
       ROUND(bills.collected-tx.collected,2) AS collection_difference,
       ROUND(bills.failed,2) AS bill_failed,
       ROUND(tx.failed,2) AS transaction_failed,
       ROUND(bills.failed-tx.failed,2) AS failed_difference,
       CASE WHEN ABS(bills.collected-tx.collected)<0.01 AND ABS(bills.failed-tx.failed)<0.01
            THEN 'PASS' ELSE 'REVIEW' END AS result
FROM bills CROSS JOIN tx;

-- 06: Bill-level source data integrity (one bill per row, nonnegative amounts).
SELECT '06_FINANCIAL_DATA_QUALITY' AS section,
       COUNT(*) - COUNT(DISTINCT bill_id) AS duplicate_bill_ids,
       COUNT(*) FILTER (WHERE billed_amount IS NULL OR billed_amount < 0) AS invalid_billed_amount,
       COUNT(*) FILTER (WHERE collected_amount < 0 OR failed_attempt_amount < 0) AS invalid_attempt_amount,
       COUNT(*) FILTER (WHERE collected_amount > billed_amount) AS over_collected_bills,
       COUNT(*) FILTER (WHERE NOT has_transaction_history) AS no_transaction_history
FROM analytics.pbi_fact_billing
WHERE bill_date >= DATE '2024-01-01' AND bill_date < DATE '2027-01-01';
ROLLBACK;
