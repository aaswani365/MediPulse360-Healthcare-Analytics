# MediPulse360
## Healthcare Operations & Revenue Intelligence

**PostgreSQL | Python | SQL | Power BI | Data Quality | ETL Automation**

**Project Status:** In Progress  
**Development Track:** Extended Healthcare Analytics Case Study

MediPulse360 is an end-to-end healthcare analytics portfolio project designed to analyze hospital operations, appointment performance, doctor utilization, patient experience, billing, and revenue collection.

The project combines relational data modeling, synthetic data engineering, historical data expansion, financial reconciliation, and interactive Power BI reporting.

> **Current milestone:** Historical data expansion completed and Step 40F read-only automation validation passed. Unattended production ingestion and automated Power BI refresh are not yet implemented.

---

## 1. Business Problem

Healthcare organizations need reliable operational and financial reporting to understand:

- Appointment completion, cancellations, and no-shows.
- Doctor and department workload.
- Treatment activity and patient engagement.
- Billing performance and payment collection.
- Failed payments and financial reconciliation.
- Data quality, traceability, and reporting consistency.

MediPulse360 provides an analytical foundation for investigating these questions through PostgreSQL and Power BI.

## 2. Technology Stack

| Layer | Technology |
|---|---|
| Database | PostgreSQL |
| Data engineering | Python, SQL |
| Database access | psycopg |
| Data modeling | Relational model and reporting views |
| Data quality | SQL validation and audit records |
| Analytics | PostgreSQL analytics views |
| Visualization | Microsoft Power BI, DAX |
| Automation | Python orchestration and JSON reports |
| Version control | Git and GitHub (repository setup pending) |

## 3. System Architecture

```text
Source CSV datasets
        |
        v
Raw data ingestion
        |
        v
Staging and validation
        |
        v
PostgreSQL core model
        |
        +---- Audit and data quality
        |
        v
Analytics and Power BI views
        |
        v
Power BI dashboards
```

The database uses five schemas:

| Schema | Purpose |
|---|---|
| raw | Source data landing |
| staging | Intermediate transformation |
| core | Validated operational entities |
| analytics | Reporting and analytical views |
| audit | ETL execution and data quality tracking |

## 4. Data Model

The expanded core model includes:

- Patients
- Doctors
- Departments
- Doctor-department mappings
- Doctor schedules
- Appointments
- Treatments
- Billing
- Payment transactions
- Patient feedback

Relationships, primary keys, foreign keys, and business constraints were validated during development.

## 5. Project Development Strategy

### Phase 1 ? Original Case Study

Establish the original healthcare dataset and develop the SQL foundation.

Key activities:

- Import the original CSV datasets.
- Validate source records.
- Build the PostgreSQL core model.
- Explore appointment, treatment, and billing relationships.

### Phase 2 ? Extended Analytics Model

Expand the project beyond the original case study.

Key activities:

- Generate synthetic operational records.
- Add departments and doctor schedules.
- Add payment transactions and patient feedback.
- Introduce audit and provenance records.
- Create analytical reporting views.
- Build Power BI dashboards.

### Phase 3 ? Historical Expansion

Generate and validate additional historical records to test reporting consistency across multiple years.

**Status: Completed.**

### Phase 4 ? Automation Validation

Implement preflight checks, incremental ingestion previews, audit support, financial reconciliation, and integrated orchestration.

**Status: Read-only validation completed.**

### Phase 5 ? Production Automation

Planned work includes controlled write-mode orchestration, scheduling, monitoring, safe retries, and Power BI refresh integration.

**Status: Not yet implemented or certified.**

## 6. MediPulse360 ? Data Expansion Lifecycle

### Original Data

The initial case study contains records from 2023.

### Expanded Data

Synthetic records were generated to support a larger healthcare analytics model, including operational and financial activity in 2026.

### Historical Backfill

The missing reporting years, 2024 and 2025, were subsequently generated, validated, and imported.

| Year | Appointment records |
|---|---:|
| 2023 | 200 |
| 2024 | 30,000 |
| 2025 | 40,000 |
| 2026 | 49,808 |
| **Total** | **120,008** |

The previously identified 2024?2025 reporting gap has been filled.

The validated 2026 data extends through November 28, 2026.

### Data Expansion Workflow

```text
Generate synthetic records
           |
           v
Validate generated datasets
           |
           v
Check database readiness
           |
           v
Import validated records
           |
           v
Run post-import validation
           |
           v
Reconcile reporting metrics
           |
           v
Validate Power BI reporting views
```

The historical backfill is complete. Re-running historical imports is not part of the current read-only orchestration workflow.

## 7. Power BI Dashboard

**Report:** `powerbi/MediPulse360_Healthcare_Operations_Revenue_Intelligence.pbix`

The Power BI report contains eight analytical pages:

| Page | Business focus |
|---|---|
| Executive Overview | Hospital performance summary |
| Appointments | Appointment outcomes and trends |
| Doctor Performance | Doctor workload and activity |
| Department Analytics | Department-level performance |
| Revenue & Collection | Billing and payment performance |
| Patient Analytics | Patient activity and segmentation |
| Patient Experience | Feedback and satisfaction |
| Operational Efficiency | Operational performance indicators |

### Dashboard Preview

![Executive Overview](powerbi/screenshots/01_executive_overview/.jpg)

Additional dashboard screenshots are available in `powerbi/screenshots/`.

### Power BI Data Model

The reporting layer includes ten validated `pbi_` views:

- Four dimension views.
- Six fact views.

See [Power BI Connection and Relationship Setup](docs/20_PowerBI_Connection_Relationship_Setup.md).

## 8. Financial Analytics and Reconciliation

The financial validation covers the expanded 2024?2026 reporting scope.

| KPI | Validated value |
|---|---:|
| Bills | 83,805 |
| Total billed | INR 200,883,658.09 |
| Successful collections | INR 168,890,037.90 |
| Collection rate | 84.07% |
| Failed payment amount | INR 15,180,103.63 |

Financial checks confirmed:

- Zero collection reconciliation difference.
- Zero failed-payment reconciliation difference.
- No duplicate bill IDs.
- No invalid billed amounts.
- No over-collected bills.
- No bills missing transaction history.

Financial reconciliation SQL:

`scripts/39_financial_kpi_reconciliation.sql`

## 9. Automation Architecture

| Component | Responsibility |
|---|---|
| 40A | Database preflight validation |
| 40B | Pipeline orchestration |
| 40C | Audit logging and schema verification |
| 40D | Incremental master-data loader |
| 40F | Read-only financial validation |

### Step 40F ? Integrated Validation Results

| Validation | Result |
|---|---|
| Preflight | 24 PASS / 0 FAIL |
| Incoming CSV checks | 9 PASS |
| Incremental previews | 9 PASS |
| Financial reconciliation | PASS |
| Integrated orchestration | 20 PASS / 0 FAIL |
| Database write mode | Disabled |

The integrated workflow checks nine incoming CSV files and previews incremental inserts without applying database changes.

### Run Read-Only Validation

Activate or use the configured Python environment, install the dependencies in `requirements.txt`, and configure PostgreSQL connection values in your local `.env` file.

Run the integrated dry-run workflow:

```powershell
.\.venv\Scripts\python.exe automation\40B_pipeline_orchestrator.py --run-dry-run
```

This command does not pass the incremental loader's `--apply` flag.

**Important:** The integrated dry run is not a production ingestion workflow.

For complete validation evidence, see:

[Step 40F Automation Validation Report](docs/STEP_40F_AUTOMATION_VALIDATION_REPORT.md)

## 10. Repository Structure

```text
medipulse360/
|-- assets/
|-- automation/
|-- config/
|-- data/                 # Local datasets; excluded from Git
|-- docs/
|-- logs/                 # Local execution reports; excluded from Git
|-- powerbi/
|   |-- dax/
|   `-- screenshots/
|-- reports/
|-- scripts/
|-- sql/
|-- tests/
|-- .gitignore
|-- requirements.txt
`-- README.md
```

### Key Directories

| Directory | Purpose |
|---|---|
| automation | Validation, orchestration, and incremental loading |
| config | Project configuration |
| data | Local source and generated datasets |
| docs | Technical documentation |
| logs | Local execution reports |
| powerbi | Power BI report, DAX, and screenshots |
| reports | Dashboard and development evidence |
| scripts | Synthetic generation, historical expansion, and reconciliation |
| sql | Database schema, validation, and analytics SQL |
| tests | Project test resources |

## 11. Data Quality and Validation

The project includes:

- Source-data validation.
- Core model constraints.
- Primary-key and foreign-key verification.
- Historical data consistency checks.
- Incremental duplicate detection.
- Audit and provenance tracking.
- Financial KPI reconciliation.
- Power BI reporting-view validation.

Twelve core foreign-key relationships were checked with zero detected orphans.

## 12. Setup Notes

1. Install Python and PostgreSQL.
2. Create and configure a Python virtual environment.
3. Install dependencies from `requirements.txt`.
4. Configure database connection settings in a local `.env` file.
5. Prepare the PostgreSQL database and required schemas using the SQL scripts.
6. Import or generate the datasets according to the documented development sequence.
7. Validate the database and reporting views.
8. Open the Power BI report and configure the PostgreSQL connection.

**Dataset availability:** The local `data/` directory is excluded from Git. The repository is not yet a fully self-contained, one-command deployment.

Never commit credentials or production patient information. The expanded project uses synthetic records for portfolio development.

## 13. Known Limitations

- Unattended production ingestion is not implemented.
- Write-mode orchestration is not enabled in Step 40B.
- Historical backfill is deliberately excluded from the integrated dry run.
- Automated Power BI refresh is not implemented.
- Production scheduling and monitoring remain pending.
- The repository does not currently publish the complete local datasets.
- The validated read-only workflow does not independently certify production write-mode idempotency.

## 14. Future Enhancements

- Controlled production ingestion with explicit authorization.
- Stronger per-record validation.
- Retry, recovery, and monitoring controls.
- Scheduled pipeline execution.
- Power BI refresh integration.
- Additional automated regression tests.
- Improved reproducibility and deployment documentation.

## Testing & Validation

MediPulse360 includes a synthetic testing package for
incremental ingestion, data quality, rollback, failure
auditing, and recovery scenarios.

### Testing Dataset

| Test category | Files | Records |
|---|---:|---:|
| Controlled rollback | 3 | 3 |
| Failure audit | 2 | 2 |
| Invalid input | 3 | 3 |
| Recovery | 3 | 6 |
| Additional feedback rollback | 1 | 2 |
| **Total** | **12** | **16** |

Test fixtures are available in [`tests/fixtures/`](tests/fixtures/).

### Validation Results

- Step 40A preflight: **24 PASS / 0 FAIL**
- Step 40B integrated dry run: **20 PASS / 0 FAIL**
- Step 40F financial validation: **3 PASS / 0 FAIL**
- Foreign-key integrity: **12 relationships, zero orphans**
- Financial reconciliation differences: **INR 0.00**

Controlled rollback and recovery scenarios were previously
tested successfully during development.

The integrated dry run does not execute all 12 test fixtures.
Automated regression coverage for these fixtures remains planned.

### Testing Documentation

See [Testing and Validation](docs/TESTING_AND_VALIDATION.md)
for the fixture inventory, expected outcomes, evidence,
limitations, and future testing improvements.

---

## 15. Project Status

| Milestone | Status |
|---|---|
| PostgreSQL core and expanded model | Completed |
| Synthetic data expansion | Completed |
| Historical 2024?2025 backfill | Completed |
| Power BI dashboard development | Completed |
| Step 40F read-only validation | Completed |
| Production orchestration | Planned |
| Scheduled Power BI refresh | Planned |
| GitHub publication | Pending |

**MediPulse360 V2 remains in progress.**

---

*This project demonstrates practical SQL, Python, PostgreSQL, Power BI, data modeling, data quality, and analytics engineering skills through a healthcare operations case study.*
