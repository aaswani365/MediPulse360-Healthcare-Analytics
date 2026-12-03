# MediPulse 360 | Script 20 — Power BI Connection and Relationship Setup

**Database:** `medipulse360_db`  
**Prerequisite:** Script 19 passed (10/10 row counts, 10/10 keys, date coverage).  
**Deliverable:** `MediPulse360_Healthcare_Analytics.pbix`  
**Mode:** Import. **No database changes.**

## 1. Connect to PostgreSQL

1. Open **Power BI Desktop** → **Home → Get data → PostgreSQL database**.
2. Server: `localhost:5432` (or your actual PostgreSQL host and port). Database: `medipulse360_db`.
3. Select **Import**, not DirectQuery. Authenticate using your PostgreSQL database credentials. Do not save credentials in your GitHub repository.
4. If prompted, install the current supported PostgreSQL/Npgsql provider and restart Power BI Desktop.
5. In Navigator, select **only** the following 10 views from the `analytics` schema. Select **Transform Data**.

| View | Expected rows |
|---|---:|
| `pbi_dim_date` | 2,556 |
| `pbi_dim_department` | 12 |
| `pbi_dim_doctor` | 150 |
| `pbi_dim_patient` | 15,000 |
| `pbi_fact_appointments` | 50,000 |
| `pbi_fact_billing` | 35,000 |
| `pbi_fact_doctor_schedules` | 29,457 |
| `pbi_fact_feedback` | 21,654 |
| `pbi_fact_payment_transactions` | 34,800 |
| `pbi_fact_treatments` | 35,000 |

## 2. Power Query checks

- Confirm key IDs (e.g., `patient_id`, `doctor_id`, `appointment_id`, `bill_id`) are **Text**, not Whole Number.
- Confirm `date_key`, `appointment_date`, `treatment_date`, `bill_date`, `transaction_date`, `submitted_date`, `schedule_date` are **Date** (not Date/Time).
- Confirm `billed_amount`, `collected_amount`, `transaction_amount`, `successful_collection`, `treatment_cost` are **Fixed decimal number** (or Decimal number if necessary); ensure no conversion errors.
- Confirm flags such as `has_transaction_history`, `is_completed`, `is_cancelled`, `is_no_show` are **True/False**.
- Do **not** remove the 200 original billing records without transaction history.
- Select **Close & Apply**. If automatic relationships appear, inspect and remove unwanted fact-to-fact or ambiguous relationships.

## 3. Relationships — create manually in Model view

All relationships below: **Many-to-one (*:1)** from fact to dimension, **Single** cross-filter direction from dimension to fact, **Active**. The dimension column must be on the `1` side.

### Date dimension

| Dimension column | Fact column |
|---|---|
| `pbi_dim_date[date_key]` | `pbi_fact_appointments[appointment_date]` |
| `pbi_dim_date[date_key]` | `pbi_fact_treatments[treatment_date]` |
| `pbi_dim_date[date_key]` | `pbi_fact_billing[bill_date]` |
| `pbi_dim_date[date_key]` | `pbi_fact_payment_transactions[transaction_date]` |
| `pbi_dim_date[date_key]` | `pbi_fact_feedback[submitted_date]` |
| `pbi_dim_date[date_key]` | `pbi_fact_doctor_schedules[schedule_date]` |

### Patient dimension

Connect `pbi_dim_patient[patient_id]` to `[patient_id]` in each of: `pbi_fact_appointments`, `pbi_fact_treatments`, `pbi_fact_billing`, `pbi_fact_payment_transactions`, `pbi_fact_feedback`.

### Doctor dimension

Connect `pbi_dim_doctor[doctor_id]` to `[doctor_id]` in each of: `pbi_fact_appointments`, `pbi_fact_treatments`, `pbi_fact_billing`, `pbi_fact_feedback`, `pbi_fact_doctor_schedules`.

### Department dimension

Connect `pbi_dim_department[department_id]` to `[department_id]` in `pbi_fact_appointments` and `pbi_fact_doctor_schedules`.

**Expected total: 18 active relationships** (6 date + 5 patient + 5 doctor + 2 department). Do not create a department-to-doctor relationship or active fact-to-fact relationships. The doctor primary department represents a *current* assignment, not necessarily a historical appointment department. Department slicers will filter appointments and schedules directly, but not billing or treatments without a separate explicit attribution design.

## 4. Date-table configuration

1. Select `pbi_dim_date` in Model/Data view.
2. **Table tools → Mark as date table** → select `[date_key]`.
3. Select `[month_short]` → **Column tools → Sort by column** → `[month_number]`.
4. For visuals across multiple years, prefer `[year_month]` rather than month name alone.
5. Use the date dimension's `[date_key]` for a shared date slicer. Note: each fact is filtered by its own event date (appointment date, bill date, transaction date, etc.), so cross-metric date comparisons must state which event date is used.

## 5. Create initial DAX measures

In **Modeling → New table**, create a dedicated measures holder:

```dax
_Measures = DATATABLE("MeasureHolder", STRING, {{"Measures"}})
```

Hide its `MeasureHolder` column. Add the following measures to `_Measures` using **New measure** (one at a time):

```dax
Total Appointments = COUNTROWS(pbi_fact_appointments)
```

```dax
Completed Appointments =
CALCULATE([Total Appointments], pbi_fact_appointments[appointment_status] = "Completed")
```

```dax
Cancelled Appointments =
CALCULATE([Total Appointments], pbi_fact_appointments[appointment_status] = "Cancelled")
```

```dax
No-show Appointments =
CALCULATE([Total Appointments], pbi_fact_appointments[appointment_status] = "No-show")
```

```dax
Completion Rate % = DIVIDE([Completed Appointments], [Total Appointments])
```

```dax
Cancellation Rate % = DIVIDE([Cancelled Appointments], [Total Appointments])
```

```dax
No-show Rate % = DIVIDE([No-show Appointments], [Total Appointments])
```

```dax
Total Billed = SUM(pbi_fact_billing[billed_amount])
```

```dax
Successful Collections = SUM(pbi_fact_billing[collected_amount])
```

```dax
Covered Billed =
CALCULATE([Total Billed], pbi_fact_billing[has_transaction_history] = TRUE())
```

```dax
Covered Collections =
CALCULATE([Successful Collections], pbi_fact_billing[has_transaction_history] = TRUE())
```

```dax
Covered Collection Rate % = DIVIDE([Covered Collections], [Covered Billed])
```

```dax
Feedback Count = COUNTROWS(pbi_fact_feedback)
```

```dax
Average Rating = AVERAGE(pbi_fact_feedback[rating])
```

```dax
Positive Rating Count =
CALCULATE([Feedback Count], pbi_fact_feedback[rating] >= 4)
```

```dax
Positive Rating % = DIVIDE([Positive Rating Count], [Feedback Count])
```

Set percent measures to **Percentage** with 2 decimal places. Set financial measures to appropriate currency display. These are baseline measures, not the complete dashboard DAX library.

## 6. Baseline verification — no filters selected

Create a temporary **Model QA** report page with Card visuals. Compare with the validated Script 18 output:

| Measure | Expected |
|---|---:|
| Total Appointments | 50,000 |
| Completed Appointments | 34,943 |
| Cancelled Appointments | 8,444 |
| No-show Appointments | 6,562 |
| Completion Rate % | 69.89% |
| Cancellation Rate % | 16.89% |
| No-show Rate % | 13.12% |
| Total Billed | ₹84,536,915.37 |
| Successful Collections | ₹60,247,336.58 |
| Covered Billed | ₹83,985,665.52 |
| Covered Collection Rate % | 71.74% |
| Feedback Count | 21,654 |
| Average Rating | 3.74 (rounded) |
| Positive Rating Count | 14,351 |
| Positive Rating % | 66.27% |

**Important:** The 200 original bills have no payment transaction history. Their payment status is **unknown**, not necessarily unpaid. Never calculate the covered collection rate using all 35,000 bills as denominator.

## 7. Evidence and sign-off

Save the PBIX as `MediPulse360_Healthcare_Analytics.pbix` under your project report directory (e.g., `powerbi/`). Save evidence under `assets/validation/script_20/`:

1. `20_01_PostgreSQL_Imported_Tables.png` — 10 imported views in Power BI.
2. `20_02_Model_Relationships.png` — Model view showing the 18 active dimension-to-fact relationships; use multiple screenshots if labels are not readable.
3. `20_03_Model_QA_KPIs.png` — Baseline measures against the SQL results.

**STOP conditions:** Any incorrect row count, unexpected many-to-many relationship, bidirectional relationship, multiple active paths, Power Query error, or KPI mismatch. Correct these before designing report pages.

**Next:** Script 21 — DAX KPI Measures and Report Blueprint, after the Power BI model passes QA.
