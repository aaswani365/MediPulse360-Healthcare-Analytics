# MediPulse360 V2 ? Testing and Validation

**Project status:** In Progress
**Testing package:** 12 synthetic CSV fixtures
**Database:** PostgreSQL

## 1. Testing Objectives

MediPulse360 testing focuses on:

- Data integrity and business-rule enforcement
- Incremental ingestion validation
- Invalid input rejection
- Transaction rollback
- Failed-operation audit records
- Recovery after failure
- Financial reconciliation
- Read-only pipeline orchestration

## 2. Test Fixture Inventory

All fixtures are located in `tests/fixtures/`.

| Fixture | Rows | Intended scenario |
|---|---:|---|
| controlled_rollback_appointment.csv | 1 | Controlled appointment rollback |
| controlled_rollback_appointment_status.csv | 1 | Status update rollback |
| controlled_rollback_patient_feedback.csv | 1 | Feedback rollback |
| failure_audit_appointment_status.csv | 1 | Missing appointment failure audit |
| failure_audit_billing_reconciliation.csv | 1 | Missing bill failure audit |
| invalid_appointment_status.csv | 1 | State-dependent status validation |
| invalid_billing_reconciliation.csv | 1 | Invalid calendar date |
| invalid_patient_feedback.csv | 1 | Invalid feedback rating |
| recovery_appointment_status.csv | 2 | Status recovery |
| recovery_appointments.csv | 2 | Appointment recovery |
| recovery_patient_feedback.csv | 2 | Feedback recovery |
| rollback_patient_feedback.csv | 2 | Mixed valid and invalid FK rollback |

**Total: 12 files, 16 records.**

## 3. Expected Test Behavior

### Invalid Input

- A feedback rating of 6 must be rejected.
- An invalid date such as 2026-13-28 must be rejected.
- Missing referenced records must not create invalid relationships.
- Appointment status transitions must follow the loader's
  supported state and expected-status rules.

The appointment-status fixture is state-dependent.
Its filename alone does not establish that its transition
is invalid in every database state.

### Transaction Rollback

When a transactional operation fails, previously staged
changes in that transaction should not remain committed.

### Failure Audit

Failed operations should produce an appropriate audit record
without incorrectly reporting successful ingestion.

### Recovery

After a controlled failure, corrected valid records should
be processed successfully without duplicating existing IDs.

These are expected behaviors. Fixture inspection alone
does not demonstrate that each scenario passed.

## 4. Previously Completed Validation

Development validation has established:

| Validation area | Recorded result |
|---|---|
| Step 40A preflight | 24 PASS / 0 FAIL |
| Step 40B integrated dry run | 20 PASS / 0 FAIL |
| Step 40F financial checks | 3 PASS / 0 FAIL |
| Core foreign-key checks | 12 relationships; zero orphans |
| Financial reconciliation differences | INR 0.00 |
| Controlled rollback and recovery | Previously tested successfully |

See `STEP_40F_AUTOMATION_VALIDATION_REPORT.md`
for detailed validation results.

The integrated dry run does not rerun every rollback,
failure-audit, and recovery fixture.

## 5. Read-Only Validation Command

From the project root, using the configured Python
virtual environment and PostgreSQL database:

```powershell
.\.venv\Scripts\python.exe automation\40B_pipeline_orchestrator.py --run-dry-run
```

The command previews incremental inserts and runs financial
validation without passing the loader's `--apply` flag.

## 6. Test Evidence and Limitations

- The 12 fixtures were copied from `data/testing/`.
- SHA-256 hashes matched the original files.
- The fixtures use synthetic test identifiers and descriptions.
- Fixture copying did not modify the PostgreSQL database.
- Automated regression tests for all 12 fixtures are not
  yet included in this repository.
- Write-mode tests require a controlled test database,
  explicit authorization, and rollback safeguards.
- Existing test outcomes depend on the database state
  and should not be treated as universally reproducible
  without documented setup and assertions.

## 7. Planned Improvements

1. Add automated test runners and assertions.
2. Create isolated test database setup and teardown.
3. Add expected outcome metadata for each fixture.
4. Test repeated ingestion for idempotency.
5. Verify audit records after failed operations.
6. Integrate regression testing into the development workflow.

## 8. Publication Notes

The fixtures are intended for synthetic testing only.
Review staged files before public GitHub publication.

The complete local `data/` directory is excluded by
`.gitignore`; approved fixtures reside in `tests/fixtures/`.
