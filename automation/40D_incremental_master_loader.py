"""MediPulse360 Step 40D — transactional master-data incremental loader.

Default is read-only. --apply inserts new records including test treatments; --operation update-status allows guarded test appointment completion.
Insert mode skips existing IDs. Status update mode only changes MP40D-A-* Scheduled to Completed.
Uses .env and DB_* / PG* variables compatible with Step 40D preview.
"""
import argparse
import csv
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

# ============================================================================
# 1. CONFIGURATION: project paths, CSV schemas, and database keys
# ============================================================================
# ROOT points to the repository directory, one level above /automation.
# SCHEMAS defines the expected columns for each of the nine supported entities.
# KEYS identifies the unique record identifiers used for duplicate detection.
# DATE_FIELDS lists columns that must contain ISO-format calendar dates.
ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = {
    'patients': ['patient_id','first_name','last_name','gender','date_of_birth','contact_number','address','registration_date','insurance_provider','insurance_number','email'],
    'doctors': ['doctor_id','first_name','last_name','specialization','phone_number','years_experience','hospital_branch','email'],
    'doctor_departments': ['doctor_id','department_id','is_primary','assigned_from','assigned_until'],
    'doctor_schedules': ['schedule_id','doctor_id','department_id','schedule_date','start_time','end_time','slot_minutes','schedule_status','source_type'],
    'appointments': ['appointment_id','patient_id','doctor_id','appointment_date','appointment_time','reason_for_visit','status'],
    'treatments': ['treatment_id','appointment_id','treatment_type','description','cost','treatment_date'],
    'billing': ['bill_id','patient_id','treatment_id','bill_date','amount','payment_method','payment_status'],
    'payment_transactions': ['transaction_id','bill_id','transaction_at','transaction_amount','payment_method','transaction_status','gateway_reference','failure_reason','source_type'],
    'patient_feedback': ['feedback_id','appointment_id','patient_id','rating','feedback_category','comments','submitted_at','source_type'],
}
DATE_FIELDS = {'date_of_birth','registration_date','assigned_from','assigned_until','schedule_date','appointment_date','treatment_date','bill_date'}
KEYS = {'patients': ['patient_id'], 'doctors': ['doctor_id'], 'doctor_departments': ['doctor_id','department_id'], 'doctor_schedules': ['schedule_id'], 'appointments': ['appointment_id'], 'treatments': ['treatment_id'], 'billing': ['bill_id'], 'payment_transactions': ['transaction_id'], 'patient_feedback': ['feedback_id']}

# ============================================================================
# 2. DATABASE CONNECTION
# ============================================================================
# Load connection settings from the project's .env file. DATABASE_URL takes
# precedence; otherwise DB_*, PG*, and POSTGRES_* environment variables are
# checked in order. The connection itself is managed by each calling operation.
def connect():
    from dotenv import load_dotenv
    import psycopg2
    load_dotenv(ROOT / '.env')
    url = os.getenv('DATABASE_URL')
    if url:
        return psycopg2.connect(url, connect_timeout=10)
    kw = dict(dbname=os.getenv('DB_NAME') or os.getenv('PGDATABASE') or os.getenv('POSTGRES_DB') or 'medipulse360_db',
              user=os.getenv('DB_USER') or os.getenv('PGUSER') or os.getenv('POSTGRES_USER') or 'postgres',
              password=os.getenv('DB_PASSWORD') or os.getenv('PGPASSWORD') or os.getenv('POSTGRES_PASSWORD'),
              host=os.getenv('DB_HOST') or os.getenv('PGHOST') or 'localhost',
              port=os.getenv('DB_PORT') or os.getenv('PGPORT') or '5432', connect_timeout=10)
    return psycopg2.connect(**kw)


# ============================================================================
# 3. STEP 40E: INDEPENDENT FAILURE AUDITING
# ============================================================================
# Important: call this AFTER the failed business transaction has exited.
# It opens a fresh connection so the Failed audit row can commit even when
# the original INSERT/UPDATE transaction was rolled back.
# An audit-write failure is reported separately and does not hide the first
# business error.
def record_failed_run(pipeline_name, entity, error, rows_read=0):
    """Persist a failed ETL execution in a separate transaction."""
    from uuid import uuid4

    # A random suffix makes failure-audit batch IDs unique across retries.
    batch_id = (
        f"STEP40E-FAILED-{entity.upper()}-"
        f"{uuid4().hex[:12]}"
    )

    error_message = f"{type(error).__name__}: {error}"

    try:
        with connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT current_database()")
                database = cur.fetchone()[0]

                if database != "medipulse360_db":
                    raise RuntimeError(
                        f"Refusing failure audit against {database}"
                    )

                cur.execute(
                    """
                    INSERT INTO audit.etl_runs (
                        pipeline_name,
                        batch_id,
                        run_status,
                        finished_at,
                        rows_read,
                        rows_inserted,
                        rows_rejected,
                        error_message
                    )
                    VALUES (
                        %s, %s, 'Failed',
                        CURRENT_TIMESTAMP,
                        %s, 0, %s, %s
                    )
                    RETURNING run_id
                    """,
                    (
                        pipeline_name,
                        batch_id,
                        rows_read,
                        0,
                        error_message[:4000],
                    ),
                )

                run_id = cur.fetchone()[0]

        print(
            f"[AUDIT] Failed execution recorded: run_id={run_id}",
            file=sys.stderr,
        )
        return run_id

    except Exception as audit_error:
        print(
            "[AUDIT ERROR] Could not persist failure audit: "
            f"{type(audit_error).__name__}: {audit_error}",
            file=sys.stderr,
        )
        return None

# ============================================================================
# 4. CSV INGESTION AND INPUT VALIDATION
# ============================================================================
# Read one entity-specific CSV, enforce exact headers and unique IDs, normalize
# blank cells to None, and convert selected values to Python date/time/Decimal
# types. Reject invalid input BEFORE any business database write.
# All MP40D-* prefix rules below protect the synthetic test-data namespace.
def read_csv(path, entity):
    allowed = SCHEMAS[entity]
    with path.open(encoding='utf-8-sig', newline='') as fh:
        reader = csv.DictReader(fh)
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)) or set(fields) != set(allowed):
            raise ValueError(f'CSV headers must match exactly: {allowed}')
        rows = list(reader)
    if not rows:
        raise ValueError('CSV is empty')
    # Composite keys (for doctor_departments) are handled as tuples.
    # Duplicate or blank keys are rejected before processing individual rows.
    keys = KEYS[entity]
    ids = [tuple((r.get(k) or '').strip() for k in keys) for r in rows]
    if any(not all(parts) for parts in ids) or len(set(ids)) != len(ids):
        raise ValueError('Blank or duplicate primary keys in CSV')
    for i, row in enumerate(rows, start=2):
        if None in row:
            raise ValueError(f'CSV row {i} contains unexpected extra fields')
        for col in allowed:
            val = (row.get(col) or '').strip()
            row[col] = val if val else None
            if col in DATE_FIELDS and val:
                from datetime import date
                try: date.fromisoformat(val)
                except ValueError as e: raise ValueError(f'Invalid {col} on CSV line {i}: {val}') from e
        # Entity-specific CSV rules begin here. These validate data types,
        # permitted values, required references, and synthetic-data safeguards.
        if entity == 'doctors' and row['years_experience'] is not None:
            try: exp = int(row['years_experience'])
            except ValueError as e: raise ValueError(f'Invalid years_experience at line {i}') from e
            if exp < 0 or exp > 80: raise ValueError(f'Out-of-range years_experience at line {i}')
            row['years_experience'] = exp
        if entity == 'doctor_departments':
            flag = (row['is_primary'] or '').lower()
            if flag not in ('true', 'false'):
                raise ValueError(f'is_primary must be true or false on line {i}')
            row['is_primary'] = flag == 'true'
            if row['assigned_from'] and row['assigned_until'] and row['assigned_until'] < row['assigned_from']:
                raise ValueError(f'assigned_until precedes assigned_from on line {i}')
        # Feedback must belong to an MP40D test appointment and patient,
        # have a 1-5 integer rating, and include a timezone-aware timestamp.
        if entity == 'patient_feedback':
            from datetime import datetime as dt
            required = ('feedback_id', 'appointment_id', 'patient_id', 'rating', 'submitted_at', 'source_type')
            if not all(row[k] for k in required):
                raise ValueError(f'Missing required feedback fields on CSV line {i}')
            if not (row['feedback_id'].startswith('MP40D-F-')
                    and row['appointment_id'].startswith('MP40D-A-')
                    and row['patient_id'].startswith('MP40D-P-')):
                raise ValueError(f'Only MP40D test feedback, appointment and patient IDs allowed on line {i}')
            try:
                rating = int(row['rating'])
                if str(rating) != row['rating'] or not 1 <= rating <= 5:
                    raise ValueError('Rating must be an integer between 1 and 5')
                row['rating'] = rating
            except (ValueError, TypeError) as exc:
                raise ValueError(f'Invalid rating on CSV line {i}') from exc
            if row['source_type'] != 'Synthetic':
                raise ValueError(f'Test feedback must be Synthetic on CSV line {i}')
            try:
                submitted = dt.fromisoformat(row['submitted_at'])
                if submitted.tzinfo is None or submitted.utcoffset() is None:
                    raise ValueError('Timezone offset required')
                row['submitted_at'] = submitted
            except ValueError as exc:
                raise ValueError(f'Invalid timezone-aware submitted_at on CSV line {i}') from exc
        # Payment events require consistent status-specific fields:
        # failed payments need a reason; successful payments need a reference.
        if entity == 'payment_transactions':
            from decimal import Decimal, InvalidOperation
            from datetime import datetime as dt
            if not all(row[k] for k in ('transaction_id', 'bill_id', 'transaction_at',
                                         'transaction_amount', 'payment_method',
                                         'transaction_status', 'source_type')):
                raise ValueError(f'Missing required payment fields on CSV line {i}')
            if not row['transaction_id'].startswith('MP40D-PT-') or not row['bill_id'].startswith('MP40D-B-'):
                raise ValueError(f'Only MP40D test transaction/bill IDs allowed on line {i}')
            if row['payment_method'] not in ('UPI', 'Card', 'Cash'):
                raise ValueError(f'Unsupported payment method on line {i}')
            if row['transaction_status'] not in ('Successful', 'Failed', 'Pending', 'Refunded'):
                raise ValueError(f'Unsupported transaction status on line {i}')
            if row['source_type'] != 'Synthetic':
                raise ValueError(f'Test transactions must have Synthetic source_type on line {i}')
            if row['transaction_status'] == 'Failed' and not row['failure_reason']:
                raise ValueError(f'Failed transaction requires failure_reason on line {i}')
            if row['transaction_status'] != 'Failed' and row['failure_reason']:
                raise ValueError(f'Unexpected failure_reason on line {i}')
            if row['transaction_status'] == 'Successful' and not row['gateway_reference']:
                raise ValueError(f'Successful transaction requires gateway_reference on line {i}')
            try:
                timestamp = dt.fromisoformat(row['transaction_at'])
                if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                    raise ValueError('timezone offset required')
                row['transaction_at'] = timestamp
            except ValueError as exc:
                raise ValueError(f'Invalid timezone-aware transaction_at on line {i}') from exc
            try:
                amount = Decimal(row['transaction_amount'])
                if not amount.is_finite() or amount <= 0 or amount.as_tuple().exponent < -2:
                    raise ValueError('transaction_amount must be positive with up to 2 decimal places')
                row['transaction_amount'] = amount
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise ValueError(f'Invalid transaction_amount on line {i}') from exc
        # Newly inserted test bills must start Pending. Later status changes
        # are performed only through the reconciliation operation.
        if entity == 'billing':
            from decimal import Decimal, InvalidOperation
            if not all(row[k] for k in ('bill_id','patient_id','treatment_id','bill_date','amount','payment_method','payment_status')):
                raise ValueError(f'Missing required billing fields on CSV line {i}')
            if not (row['bill_id'].startswith('MP40D-B-') and row['patient_id'].startswith('MP40D-P-')
                    and row['treatment_id'].startswith('MP40D-T-')):
                raise ValueError(f'Only MP40D test bill, patient, treatment IDs allowed on CSV line {i}')
            if row['payment_status'] != 'Pending':
                raise ValueError(f'New test bills must be Pending on CSV line {i}')
            if row['payment_method'] not in ('UPI','Card','Cash'):
                raise ValueError(f'Unsupported test payment method on CSV line {i}')
            try:
                amount = Decimal(row['amount'])
                if not amount.is_finite() or amount < 0 or amount.as_tuple().exponent < -2:
                    raise ValueError('amount must be nonnegative with up to 2 decimal places')
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise ValueError(f'Invalid billing amount on CSV line {i}') from exc
            row['amount'] = amount
        # Treatments must reference synthetic appointments and have a
        # nonnegative amount with at most two decimal places.
        if entity == 'treatments':
            from decimal import Decimal, InvalidOperation
            if not row['appointment_id'] or not row['treatment_type'] or not row['treatment_date']:
                raise ValueError(f'Missing required treatment fields on CSV line {i}')
            if not row['treatment_id'].startswith('MP40D-T-') or not row['appointment_id'].startswith('MP40D-A-'):
                raise ValueError(f'Only MP40D test treatment/appointment IDs are allowed on line {i}')
            try:
                cost = Decimal(row['cost'])
                if not cost.is_finite() or cost < 0 or cost.as_tuple().exponent < -2:
                    raise ValueError('cost must be nonnegative with up to 2 decimal places')
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise ValueError(f'Invalid cost on CSV line {i}') from exc
            row['cost'] = cost
        # New appointments begin Scheduled; completing them is a separate,
        # guarded update-status operation rather than an INSERT side effect.
        if entity == 'appointments':
            from datetime import time
            if not row['patient_id'] or not row['doctor_id'] or not row['appointment_date']:
                raise ValueError(f'Missing required appointment reference/date on CSV line {i}')
            try:
                if not row['appointment_time']: raise ValueError('blank time')
                row['appointment_time'] = time.fromisoformat(row['appointment_time'])
            except ValueError as e:
                raise ValueError(f'Invalid appointment_time on CSV line {i}') from e
            if row['status'] != 'Scheduled':
                raise ValueError(f'New test appointments must have Scheduled status on CSV line {i}')
        # Schedules must have valid time ranges and slot sizes; these test
        # schedules are explicitly marked Available and Synthetic.
        if entity == 'doctor_schedules':
            from datetime import time
            for field in ('start_time','end_time'):
                try:
                    if not row[field]: raise ValueError('blank')
                    row[field] = time.fromisoformat(row[field])
                except ValueError as e:
                    raise ValueError(f'Invalid {field} on CSV line {i}') from e
            if not row['schedule_date'] or not row['doctor_id'] or not row['department_id']:
                raise ValueError(f'Missing required schedule reference/date on CSV line {i}')
            if row['end_time'] <= row['start_time']:
                raise ValueError(f'End time must be after start time on CSV line {i}')
            try: slot = int(row['slot_minutes'])
            except (ValueError, TypeError) as e: raise ValueError(f'Invalid slot_minutes on CSV line {i}') from e
            duration = (row['end_time'].hour * 60 + row['end_time'].minute) - (row['start_time'].hour * 60 + row['start_time'].minute)
            if slot <= 0 or duration % slot:
                raise ValueError(f'Slot length must evenly divide shift duration on CSV line {i}')
            row['slot_minutes'] = slot
            if row['schedule_status'] != 'Available' or row['source_type'] != 'Synthetic':
                raise ValueError(f'Test schedules must be Available and Synthetic on CSV line {i}')
    # Cross-row checks prevent multiple incoming records for one logical
    # parent (appointment, treatment, or bill) in the same CSV batch.
    if entity == 'patient_feedback':
        appointment_ids = [r['appointment_id'] for r in rows]
        if len(set(appointment_ids)) != len(appointment_ids):
            raise ValueError('Only one incoming test feedback record per appointment is allowed')
    if entity == 'payment_transactions':
        bill_ids = [r['bill_id'] for r in rows]
        if len(set(bill_ids)) != len(bill_ids):
            raise ValueError('Only one incoming test transaction per bill is allowed')
    if entity == 'billing':
        treatment_ids = [r['treatment_id'] for r in rows]
        if len(treatment_ids) != len(set(treatment_ids)):
            raise ValueError('Only one incoming test bill per treatment is allowed')
    if entity == 'treatments':
        appointment_ids = [r['appointment_id'] for r in rows]
        if len(appointment_ids) != len(set(appointment_ids)):
            raise ValueError('Only one incoming test treatment per appointment is allowed')
    # Reject overlapping incoming appointments for the same doctor/date.
    # The later database checks also look for clashes with existing records.
    if entity == 'appointments':
        for i, a in enumerate(rows):
            for b in rows[i+1:]:
                if (a['doctor_id'] == b['doctor_id'] and a['appointment_date'] == b['appointment_date']
                    and abs((a['appointment_time'].hour*60+a['appointment_time'].minute) -
                            (b['appointment_time'].hour*60+b['appointment_time'].minute)) < 30):
                    raise ValueError(f'Overlapping incoming appointments for {a["doctor_id"]}')
    if entity == 'doctor_schedules':
        for i, a in enumerate(rows):
            for b in rows[i+1:]:
                if (a['doctor_id'] == b['doctor_id'] and a['schedule_date'] == b['schedule_date']
                    and a['start_time'] < b['end_time'] and b['start_time'] < a['end_time']):
                    raise ValueError(f'Overlapping incoming schedules for {a["doctor_id"]}')
    return rows

# ============================================================================
# 5. GUARDED APPOINTMENT STATUS UPDATE
# ============================================================================
# Accept only appointment_id,expected_status,new_status CSV columns.
# Allowed transition: MP40D-A-* Scheduled -> Completed.
# Without --apply, report eligible changes without modifying PostgreSQL.
# With --apply, update within a SERIALIZABLE transaction and log the run.
def update_appointment_statuses(path, apply):
    expected_columns = ['appointment_id', 'expected_status', 'new_status']

    try:
        with path.open(encoding='utf-8-sig', newline='') as fh:
            reader = csv.DictReader(fh)

            if reader.fieldnames != expected_columns:
                raise ValueError(
                    f'Status CSV headers must be {expected_columns}'
                )

            rows = list(reader)

        if not rows or len({r['appointment_id'] for r in rows}) != len(rows):
            raise ValueError('Empty file or duplicate appointment IDs')

        for row in rows:
            if (
                not row['appointment_id'].startswith('MP40D-A-')
                or row['expected_status'] != 'Scheduled'
                or row['new_status'] != 'Completed'
            ):
                raise ValueError(
                    'Only MP40D-A-* Scheduled -> Completed is permitted'
                )

    except (ValueError, OSError, UnicodeError, csv.Error, TypeError, KeyError) as exc:
        print(
            f'[FAIL] CSV validation failed: '
            f'{type(exc).__name__}: {exc}',
            file=sys.stderr
        )

        if apply:
            record_failed_run(
                pipeline_name='Step40D_Appointment_Status_Update',
                entity='appointments',
                error=exc,
                rows_read=0
            )

        raise SystemExit(1)

    
    # Prepare identifiers and the JSON report only after CSV validation.
    # Keeping this outside the validation try/except prevents undefined names.
    ids = [row['appointment_id'] for row in rows]
    report = {
        'step': '40D',
        'operation': 'update-status',
        'mode': 'APPLY' if apply else 'DRY_RUN',
        'csv': path.name,
        'rows_read': len(rows),
        'rows_updated': 0,
        'rows_already_completed': 0,
        'audit_run_id': None
    }

    try:
        with connect() as conn:
            conn.set_session(isolation_level='SERIALIZABLE', readonly=not apply)
            with conn.cursor() as cur:
                cur.execute('SELECT current_database()')
                if cur.fetchone()[0] != 'medipulse360_db':
                    raise ValueError('Unexpected database; refusing to continue')
                cur.execute('''SELECT appointment_id, status FROM core.appointments
                               WHERE appointment_id = ANY(%s) ORDER BY appointment_id FOR SHARE'''
                            if apply else
                            '''SELECT appointment_id, status FROM core.appointments
                               WHERE appointment_id = ANY(%s) ORDER BY appointment_id''', (ids,))
                found = dict(cur.fetchall())
                missing = sorted(set(ids)-set(found))
                invalid = {k:v for k,v in found.items() if v not in ('Scheduled','Completed')}
                if missing or invalid:
                    raise ValueError(f'Missing appointments: {missing}; unexpected statuses: {invalid}')
                # Completed appointments are treated as already processed:
                # rerunning the same update should not change them again.
                to_update = [k for k in ids if found[k] == 'Scheduled']
                already = [k for k in ids if found[k] == 'Completed']
                report['rows_already_completed'] = len(already)
                print(f'[PASS] Database=medipulse360_db; operation=update-status; CSV={len(ids)}; eligible={len(to_update)}; already_completed={len(already)}')
                if not apply:
                    print('[PASS] DRY RUN: no database records modified.')
                else:
                    batch_id = f'STEP40D-APPOINTMENT_STATUS-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}'
                    cur.execute('''INSERT INTO audit.etl_runs
                                   (pipeline_name,batch_id,run_status,rows_read,rows_inserted,rows_rejected)
                                   VALUES (%s,%s,'Running',%s,0,0) RETURNING run_id''',
                                ('Step40D_Appointment_Status_Update',batch_id,len(ids)))
                    run_id = cur.fetchone()[0]
                    # Update only Scheduled rows and check RETURNING for
                    # concurrent changes. Any exception aborts the transaction.
                    updated = []
                    for appointment_id in to_update:
                        cur.execute('''UPDATE core.appointments SET status='Completed'
                                       WHERE appointment_id=%s AND status='Scheduled'
                                       RETURNING appointment_id''', (appointment_id,))
                        result = cur.fetchone()
                        if result is None:
                            raise RuntimeError(f'Concurrent status change for {appointment_id}')
                        updated.append(result[0])
                    cur.execute('''UPDATE audit.etl_runs
                                   SET run_status='Succeeded', finished_at=CURRENT_TIMESTAMP
                                   WHERE run_id=%s''', (run_id,))
                    report['rows_updated'] = len(updated)
                    report['audit_run_id'] = run_id
                    print(f'[PASS] Applied: updated={len(updated)}; already_completed={len(already)}; audit run_id={run_id}')
    
    except Exception as exc:
        print(
            f'[FAIL] Transaction rolled back: '
            f'{type(exc).__name__}: {exc}',
            file=sys.stderr
        )

        if apply:
            record_failed_run(
                pipeline_name='Step40D_Appointment_Status_Update',
                entity='appointments',
                error=exc,
                rows_read=len(rows)
            )

        raise SystemExit(1)

    out = ROOT/'logs'/f'step40D_appointment_status_{"apply" if apply else "dry_run"}.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(f'Report: {out}')




# ============================================================================
# 6. PAYMENT-TO-BILL RECONCILIATION
# ============================================================================
# Compare incoming allowlisted bill details with core.billing and the linked
# core.payment_transactions row. Map transaction outcomes to bill statuses:
# Successful -> Paid, Failed -> Failed, Pending -> Pending.
# Only a Pending bill may move to a final status; --apply is required to write.
def reconcile_billing(path, apply):
    try:
        rows = read_csv(path, 'billing')

    except (ValueError, OSError, UnicodeError, csv.Error) as exc:
        print(
            f'[FAIL] CSV validation failed: '
            f'{type(exc).__name__}: {exc}',
            file=sys.stderr
        )

        if apply:
            record_failed_run(
                pipeline_name='Step40D_Billing_Status_Reconciliation',
                entity='billing',
                error=exc,
                rows_read=0
            )

        raise SystemExit(1)

    ids = [r['bill_id'] for r in rows]

    report = {'step': '40D.6C', 'entity': 'billing', 'operation': 'reconcile-payments',
              'mode': 'APPLY' if apply else 'DRY_RUN', 'csv': path.name,
              'timestamp_utc': datetime.now(timezone.utc).isoformat(),
              'rows_read': len(rows), 'rows_updated': 0, 'rows_already_reconciled': 0,
              'rows_remaining_pending': 0, 'audit_run_id': None, 'proposed_changes': []}
    try:
        with connect() as conn:
            conn.set_session(isolation_level='SERIALIZABLE', readonly=not apply)
            with conn.cursor() as cur:
                cur.execute('SELECT current_database()')
                if cur.fetchone()[0] != 'medipulse360_db':
                    raise ValueError('Unexpected database; refusing to reconcile')
                cur.execute('''SELECT bill_id, patient_id, treatment_id, bill_date,
                                      amount, payment_method, payment_status
                               FROM core.billing WHERE bill_id = ANY(%s)'''
                            + (' FOR UPDATE' if apply else ''), (ids,))
                bills = {r[0]: r for r in cur.fetchall()}
                missing = sorted(set(ids) - set(bills))
                if missing:
                    raise ValueError(f'Missing bills: {missing}')
                cur.execute('''SELECT transaction_id, bill_id, transaction_amount,
                                      payment_method, transaction_status, source_type
                               FROM core.payment_transactions
                               WHERE bill_id = ANY(%s) ORDER BY bill_id, transaction_id''', (ids,))
                # Group payment transactions by bill ID. Reconciliation
                # requires exactly one matching transaction per target bill.
                transactions = {}
                for t in cur.fetchall():
                    transactions.setdefault(t[1], []).append(t)
                changes = []
                already = 0
                pending = 0
                for incoming in rows:
                    bid = incoming['bill_id']
                    b = bills[bid]
                    if (b[1] != incoming['patient_id'] or b[2] != incoming['treatment_id']
                        or str(b[3]) != incoming['bill_date'] or b[4] != incoming['amount']
                        or b[5] != incoming['payment_method']):
                        raise ValueError(f'Bill details differ from allowlist CSV: {bid}')
                    txns = transactions.get(bid, [])
                    if len(txns) != 1:
                        raise ValueError(f'Expected exactly one transaction for {bid}; found {len(txns)}')
                    tx = txns[0]
                    if (tx[2] != b[4] or tx[3] != b[5] or tx[5] != 'Synthetic'
                        or not tx[0].startswith('MP40D-PT-')):
                        raise ValueError(f'Payment amount/method/source mismatch: {bid}')
                    # Refunds are not mapped by this reconciliation operation.
                    # Unsupported outcomes fail validation rather than guessing.
                    target = {'Successful': 'Paid', 'Failed': 'Failed', 'Pending': 'Pending'}.get(tx[4])
                    if target is None:
                        raise ValueError(f'Unsupported payment outcome for {bid}: {tx[4]}')
                    current = b[6]
                    if current not in ('Pending', target):
                        raise ValueError(f'Unexpected billing transition {bid}: {current} -> {target}')
                    if target == 'Pending':
                        pending += 1
                    elif current == target:
                        already += 1
                    else:
                        changes.append((bid, target))
                    report['proposed_changes'].append({'bill_id': bid, 'current': current,
                                                        'target': target, 'transaction_id': tx[0]})
                report['rows_already_reconciled'] = already
                report['rows_remaining_pending'] = pending
                print(f'[PASS] Database=medipulse360_db; operation=reconcile-payments; '
                      f'CSV={len(rows)}; eligible={len(changes)}; '
                      f'already_reconciled={already}; remaining_pending={pending}')
                if not apply:
                    print('[PASS] DRY RUN: no database records modified.')
                else:
                    batch_id = f'STEP40D-BILLING-RECON-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}'
                    cur.execute('''INSERT INTO audit.etl_runs
                                   (pipeline_name, batch_id, run_status, rows_read, rows_inserted, rows_rejected)
                                   VALUES (%s,%s,'Running',%s,0,0) RETURNING run_id''',
                                ('Step40D_Billing_Status_Reconciliation', batch_id, len(rows)))
                    run_id = cur.fetchone()[0]
                    # Update only eligible Pending bills. If a concurrent
                    # transaction changed the row, fail and roll back the batch.
                    for bid, target in changes:
                        cur.execute('''UPDATE core.billing SET payment_status=%s
                                       WHERE bill_id=%s AND payment_status='Pending'
                                       RETURNING bill_id''', (target, bid))
                        if cur.fetchone() is None:
                            raise RuntimeError(f'Concurrent billing status change: {bid}')
                    cur.execute('''UPDATE audit.etl_runs SET run_status='Succeeded',
                                   finished_at=CURRENT_TIMESTAMP, rows_inserted=0
                                   WHERE run_id=%s''', (run_id,))
                    report['rows_updated'] = len(changes)
                    report['audit_run_id'] = run_id
                    print(f'[PASS] Applied: updated={len(changes)}; already_reconciled={already}; '
                          f'remaining_pending={pending}; audit run_id={run_id}')
    
    except Exception as exc:
        print(
            f'[FAIL] Transaction rolled back: '
            f'{type(exc).__name__}: {exc}',
            file=sys.stderr
        )

        if apply:
            record_failed_run(
                pipeline_name='Step40D_Billing_Status_Reconciliation',
                entity='billing',
                error=exc,
                rows_read=len(rows)
            )

        raise SystemExit(1)

    out = ROOT / 'logs' / f'step40D_billing_reconciliation_{"apply" if apply else "dry_run"}.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(f'Report: {out}')


# ============================================================================
# 7. COMMAND-LINE ENTRY POINT AND INCREMENTAL INSERTION
# ============================================================================
# Examples (run from the repository root):
#   python automation/40D_incremental_master_loader.py --entity patients --csv data/example.csv
#   python automation/40D_incremental_master_loader.py --entity patients --csv data/example.csv --apply
#   python automation/40D_incremental_master_loader.py --entity appointments --operation update-status --csv data/status.csv --apply
#   python automation/40D_incremental_master_loader.py --entity billing --operation reconcile-payments --csv data/bills.csv --apply
#
# Default operation: insert. Default mode: read-only dry run.
# The operation-specific branches below route to their dedicated functions.
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--entity', choices=SCHEMAS, required=True)
    parser.add_argument('--operation', choices=['insert', 'update-status', 'reconcile-payments'], default='insert',
                        help='Insert by default; guarded status changes require an explicit operation')
    parser.add_argument('--csv', type=Path, required=True)
    parser.add_argument('--apply', action='store_true', help='Explicitly allow transactional inserts or guarded status updates')
    args = parser.parse_args()
    path = args.csv.resolve()
    if not path.is_file(): parser.error(f'CSV not found: {path}')
    if args.operation == 'update-status':
        if args.entity != 'appointments':
            parser.error('--operation update-status requires --entity appointments')
        return update_appointment_statuses(path, args.apply)
    if args.operation == 'reconcile-payments':
        if args.entity != 'billing':
            parser.error('--operation reconcile-payments requires --entity billing')
        return reconcile_billing(path, args.apply)
    
    try:
        rows = read_csv(path, args.entity)

    except (ValueError, OSError, UnicodeError, csv.Error) as e:
        print(
            f'[FAIL] CSV validation failed: '
            f'{type(e).__name__}: {e}',
            file=sys.stderr
        )

        if args.apply:
            record_failed_run(
                pipeline_name='Step40D_Incremental_Master_Load',
                entity=args.entity,
                error=e,
                rows_read=0
            )

        raise SystemExit(1)

    # Assemble entity-specific primary keys and a safe SQL identifier for
    # the core schema. psycopg2.sql handles identifiers; data uses parameters.
    keys = KEYS[args.entity]
    ids = [tuple(r[k] for k in keys) for r in rows]
    import psycopg2
    from psycopg2 import sql
    from psycopg2.extras import execute_values
    table = sql.Identifier('core', args.entity)
    conflict_keys = sql.SQL(',').join(map(sql.Identifier, keys))
    report = {'step':'40D','entity':args.entity,'mode':'APPLY' if args.apply else 'DRY_RUN',
              'csv':path.name,'timestamp_utc':datetime.now(timezone.utc).isoformat(),
              'rows_read':len(rows),'rows_inserted':0,'rows_existing':0,'audit_run_id':None}
    try:
        with connect() as conn:
            # The business transaction covers both core-table writes and
            # the Succeeded audit update, committing or rolling back together.
            conn.set_session(isolation_level='SERIALIZABLE', readonly=not args.apply)
            with conn.cursor() as cur:
                cur.execute('SELECT current_database()')
                db = cur.fetchone()[0]
                if db != 'medipulse360_db': raise RuntimeError(f'Refusing to run against {db}')
                # ---- Entity-specific database integrity checks ----
                # Check foreign keys, lifecycle states, scheduling conflicts,
                # and existing-ID consistency before attempting any INSERT.
                if args.entity == 'doctor_departments':
                    doctor_ids = sorted({r['doctor_id'] for r in rows})
                    dept_ids = sorted({r['department_id'] for r in rows})
                    cur.execute('SELECT doctor_id FROM core.doctors WHERE doctor_id = ANY(%s)', (doctor_ids,))
                    found_doctors = {r[0] for r in cur.fetchall()}
                    cur.execute('SELECT department_id FROM core.departments WHERE department_id = ANY(%s) AND is_active IS TRUE', (dept_ids,))
                    active_depts = {r[0] for r in cur.fetchall()}
                    if set(doctor_ids) - found_doctors or set(dept_ids) - active_depts:
                        raise ValueError(f'Missing doctors: {sorted(set(doctor_ids)-found_doctors)}; missing/inactive departments: {sorted(set(dept_ids)-active_depts)}')
                    cur.execute('SELECT doctor_id,department_id FROM core.doctor_departments WHERE doctor_id = ANY(%s) AND department_id = ANY(%s)', (doctor_ids,dept_ids))
                    existing = {tuple(r) for r in cur.fetchall()}
                # Feedback is allowed only for Completed appointments, must
                # match the appointment's patient, and cannot duplicate another
                # feedback entry on that appointment.
                elif args.entity == 'patient_feedback':
                    feedback_ids = [r['feedback_id'] for r in rows]
                    appointment_ids = [r['appointment_id'] for r in rows]
                    cur.execute('''SELECT feedback_id, appointment_id, patient_id, rating,
                                          feedback_category, comments, submitted_at, source_type
                                   FROM core.patient_feedback
                                   WHERE feedback_id = ANY(%s)''', (feedback_ids,))
                    existing_details = {r[0]: r for r in cur.fetchall()}
                    existing = {(k,) for k in existing_details}
                    cur.execute('''SELECT appointment_id, patient_id, appointment_date, status
                                   FROM core.appointments
                                   WHERE appointment_id = ANY(%s)''', (appointment_ids,))
                    appointments = {r[0]: r for r in cur.fetchall()}
                    for r in rows:
                        appointment = appointments.get(r['appointment_id'])
                        if appointment is None:
                            raise ValueError(f'Missing appointment: {r["appointment_id"]}')
                        if appointment[1] != r['patient_id'] or appointment[3] != 'Completed':
                            raise ValueError(f'Patient mismatch or appointment not Completed: {r["feedback_id"]}')
                        if r['submitted_at'].date() < appointment[2]:
                            raise ValueError(f'Feedback submitted before appointment date: {r["feedback_id"]}')
                        old = existing_details.get(r['feedback_id'])
                        if old is not None:
                            incoming = tuple(r[k] for k in SCHEMAS['patient_feedback'])
                            if tuple(old) != incoming:
                                raise ValueError(f'Existing feedback ID has conflicting details: {r["feedback_id"]}')
                    new_rows = [r for r in rows if (r['feedback_id'],) not in existing]
                    if new_rows:
                        cur.execute('''SELECT feedback_id, appointment_id FROM core.patient_feedback
                                       WHERE appointment_id = ANY(%s)''',
                                    ([r['appointment_id'] for r in new_rows],))
                        collisions = cur.fetchall()
                        if collisions:
                            raise ValueError(f'Existing feedback on target appointments: {collisions}')
                # Payment transaction details must match their parent bill.
                # New transactions require Pending bills; conflicting existing
                # transaction IDs and duplicate bill events are rejected.
                elif args.entity == 'payment_transactions':
                    transaction_ids = [r['transaction_id'] for r in rows]
                    bill_ids = [r['bill_id'] for r in rows]
                    cur.execute('''SELECT transaction_id, bill_id, transaction_at, transaction_amount,
                                          payment_method, transaction_status, gateway_reference,
                                          failure_reason, source_type
                                   FROM core.payment_transactions
                                   WHERE transaction_id = ANY(%s)''', (transaction_ids,))
                    existing_details = {r[0]: r for r in cur.fetchall()}
                    existing = {(k,) for k in existing_details}
                    cur.execute('''SELECT bill_id, amount, payment_method, payment_status, bill_date
                                   FROM core.billing WHERE bill_id = ANY(%s)''', (bill_ids,))
                    bills = {r[0]: r for r in cur.fetchall()}
                    for r in rows:
                        bill = bills.get(r['bill_id'])
                        if bill is None:
                            raise ValueError(f'Missing bill: {r["bill_id"]}')
                        if (bill[1] != r['transaction_amount'] or bill[2] != r['payment_method']
                            or r['transaction_at'].date() < bill[4]):
                            raise ValueError(f'Bill amount/method/date mismatch for {r["transaction_id"]}')
                        old = existing_details.get(r['transaction_id'])
                        if old is not None:
                            incoming = (r['transaction_id'], r['bill_id'], r['transaction_at'],
                                        r['transaction_amount'], r['payment_method'], r['transaction_status'],
                                        r['gateway_reference'], r['failure_reason'], r['source_type'])
                            if tuple(old) != incoming:
                                raise ValueError(f'Existing transaction ID has conflicting details: {r["transaction_id"]}')
                        elif bill[3] != 'Pending':
                            raise ValueError(f'New transaction requires Pending bill: {r["bill_id"]}')
                    new_rows = [r for r in rows if (r['transaction_id'],) not in existing]
                    if new_rows:
                        cur.execute('''SELECT transaction_id, bill_id FROM core.payment_transactions
                                       WHERE bill_id = ANY(%s)''', ([r['bill_id'] for r in new_rows],))
                        collisions = cur.fetchall()
                        if collisions:
                            raise ValueError(f'Existing transactions on new target bills: {collisions}')
                # A new bill must match a Completed treatment's patient,
                # treatment date, and amount. Existing payment statuses are
                # preserved rather than overwritten on repeat imports.
                elif args.entity == 'billing':
                    bill_ids = [r['bill_id'] for r in rows]
                    treatment_ids = [r['treatment_id'] for r in rows]
                    cur.execute('''SELECT b.bill_id, b.patient_id, b.treatment_id, b.bill_date,
                                          b.amount, b.payment_method, b.payment_status
                                   FROM core.billing b WHERE b.bill_id = ANY(%s)''', (bill_ids,))
                    existing_details = {r[0]: r for r in cur.fetchall()}
                    existing = {(k,) for k in existing_details}
                    cur.execute('''SELECT t.treatment_id, t.cost, t.treatment_date,
                                          a.patient_id, a.status
                                   FROM core.treatments t
                                   JOIN core.appointments a ON a.appointment_id=t.appointment_id
                                   WHERE t.treatment_id = ANY(%s)''', (treatment_ids,))
                    linked = {r[0]: r for r in cur.fetchall()}
                    for r in rows:
                        t = linked.get(r['treatment_id'])
                        if t is None:
                            raise ValueError(f'Missing treatment: {r["treatment_id"]}')
                        if (t[3] != r['patient_id'] or t[4] != 'Completed'
                            or str(t[2]) != r['bill_date'] or t[1] != r['amount']):
                            raise ValueError(f'Patient/status/date/amount mismatch for {r["bill_id"]}')
                        old = existing_details.get(r['bill_id'])
                        if old is not None:
                            if (old[1] != r['patient_id'] or old[2] != r['treatment_id']
                                or str(old[3]) != r['bill_date'] or old[4] != r['amount']
                                or old[5] != r['payment_method']):
                                raise ValueError(f'Existing bill ID has conflicting details: {r["bill_id"]}')
                            # Payment status may change later; do not reset or overwrite it.
                    new_rows = [r for r in rows if (r['bill_id'],) not in existing]
                    if new_rows:
                        cur.execute('''SELECT bill_id,treatment_id FROM core.billing
                                       WHERE treatment_id = ANY(%s)''',
                                    ([r['treatment_id'] for r in new_rows],))
                        collisions = cur.fetchall()
                        if collisions:
                            raise ValueError(f'Existing bills on target treatments: {collisions}')
                # Treatments require a Completed appointment on the same date.
                # Reject mismatched IDs and multiple treatments on one target
                # appointment under the loader's one-to-one test-data rules.
                elif args.entity == 'treatments':
                    appointment_ids = sorted({r['appointment_id'] for r in rows})
                    cur.execute('''SELECT appointment_id,status,appointment_date
                                   FROM core.appointments WHERE appointment_id = ANY(%s)''', (appointment_ids,))
                    found = {r[0]: (r[1],r[2]) for r in cur.fetchall()}
                    missing = sorted(set(appointment_ids)-set(found))
                    invalid = [r['treatment_id'] for r in rows if r['appointment_id'] in found and
                               (found[r['appointment_id']][0] != 'Completed' or
                                str(found[r['appointment_id']][1]) != r['treatment_date'])]
                    if missing or invalid:
                        raise ValueError(f'Missing appointments: {missing}; not Completed or treatment date differs: {invalid}')
                    cur.execute('SELECT treatment_id,appointment_id FROM core.treatments WHERE treatment_id = ANY(%s)',
                                ([r['treatment_id'] for r in rows],))
                    found_treatments = dict(cur.fetchall())
                    existing = {(key,) for key in found_treatments}
                    changed = [r['treatment_id'] for r in rows if r['treatment_id'] in found_treatments and
                               found_treatments[r['treatment_id']] != r['appointment_id']]
                    if changed:
                        raise ValueError(f'Existing treatment IDs refer to different appointments: {changed}')
                    new_rows = [r for r in rows if (r['treatment_id'],) not in existing]
                    if new_rows:
                        cur.execute('SELECT appointment_id,treatment_id FROM core.treatments WHERE appointment_id = ANY(%s)',
                                    ([r['appointment_id'] for r in new_rows],))
                        collisions = cur.fetchall()
                        if collisions:
                            raise ValueError(f'Existing treatments on new target appointments: {collisions}')
                # Check referenced patients/doctors, available 30-minute
                # schedules, and clashes with existing non-cancelled bookings.
                elif args.entity == 'appointments':
                    patient_ids = sorted({r['patient_id'] for r in rows})
                    doctor_ids = sorted({r['doctor_id'] for r in rows})
                    cur.execute('SELECT patient_id FROM core.patients WHERE patient_id = ANY(%s)', (patient_ids,))
                    found_patients = {r[0] for r in cur.fetchall()}
                    cur.execute('SELECT doctor_id FROM core.doctors WHERE doctor_id = ANY(%s)', (doctor_ids,))
                    found_doctors = {r[0] for r in cur.fetchall()}
                    if set(patient_ids) - found_patients or set(doctor_ids) - found_doctors:
                        raise ValueError(f'Missing patients: {sorted(set(patient_ids)-found_patients)}; missing doctors: {sorted(set(doctor_ids)-found_doctors)}')
                    cur.execute('SELECT appointment_id FROM core.appointments WHERE appointment_id = ANY(%s)',
                                ([r['appointment_id'] for r in rows],))
                    existing = {(r[0],) for r in cur.fetchall()}
                    from datetime import datetime as dt, timedelta
                    for r in rows:
                        if (r['appointment_id'],) in existing:
                            continue  # Insert-only reruns do not change existing appointments.
                        start = dt.combine(dt.fromisoformat(r['appointment_date']).date(), r['appointment_time'])
                        end = start + timedelta(minutes=30)
                        if end.date() != start.date():
                            raise ValueError(f'Appointment slot crosses midnight: {r["appointment_id"]}')
                        cur.execute('''SELECT 1 FROM core.doctor_schedules
                                       WHERE doctor_id=%s AND schedule_date=%s AND schedule_status='Available'
                                         AND start_time <= %s AND end_time >= %s
                                         AND slot_minutes=30 LIMIT 1''',
                                    (r['doctor_id'],r['appointment_date'],r['appointment_time'],end.time()))
                        if cur.fetchone() is None:
                            raise ValueError(f'No matching available 30-minute schedule for {r["appointment_id"]}')
                        cur.execute('''SELECT appointment_id FROM core.appointments
                                       WHERE doctor_id=%s AND appointment_date=%s
                                         AND appointment_time < %s
                                         AND appointment_time > %s
                                         AND status <> 'Cancelled' LIMIT 1''',
                                    (r['doctor_id'],r['appointment_date'],end.time(),
                                     (start-timedelta(minutes=30)).time()))
                        conflict = cur.fetchone()
                        if conflict:
                            raise ValueError(f'Appointment slot overlaps {conflict[0]} for {r["appointment_id"]}')
                # Doctor-department assignment must exist and department must
                # be active; new schedules must not overlap stored schedules.
                elif args.entity == 'doctor_schedules':
                    doctor_ids = sorted({r['doctor_id'] for r in rows})
                    dept_ids = sorted({r['department_id'] for r in rows})
                    cur.execute('SELECT doctor_id,department_id FROM core.doctor_departments WHERE doctor_id = ANY(%s) AND department_id = ANY(%s)', (doctor_ids,dept_ids))
                    valid_pairs = set(cur.fetchall())
                    cur.execute('SELECT department_id FROM core.departments WHERE department_id = ANY(%s) AND is_active IS TRUE', (dept_ids,))
                    active_depts = {r[0] for r in cur.fetchall()}
                    invalid = sorted({(r['doctor_id'],r['department_id']) for r in rows if (r['doctor_id'],r['department_id']) not in valid_pairs or r['department_id'] not in active_depts})
                    if invalid: raise ValueError(f'Invalid doctor-department assignments: {invalid}')
                    cur.execute('SELECT schedule_id FROM core.doctor_schedules WHERE schedule_id = ANY(%s)', ([r['schedule_id'] for r in rows],))
                    existing = {(r[0],) for r in cur.fetchall()}
                    # Reject overlap with existing schedules for NEW IDs; reruns of identical IDs are allowed.
                    for r in rows:
                        if (r['schedule_id'],) in existing: continue
                        cur.execute('SELECT schedule_id FROM core.doctor_schedules WHERE doctor_id=%s AND schedule_date=%s AND start_time < %s AND end_time > %s LIMIT 1',
                                    (r['doctor_id'],r['schedule_date'],r['end_time'],r['start_time']))
                        conflict = cur.fetchone()
                        if conflict:
                            raise ValueError(f'Overlapping existing schedule {conflict[0]} for doctor {r["doctor_id"]}')
                else:
                    cur.execute(sql.SQL('SELECT {} FROM {} WHERE {} = ANY(%s)').format(sql.Identifier(keys[0]),table,sql.Identifier(keys[0])), ([x[0] for x in ids],))
                    existing = {(r[0],) for r in cur.fetchall()}
                # Preview the deduplication outcome before any optional write.
                # The insert operation is idempotent: existing IDs are skipped.
                report['rows_existing'] = len(existing)
                print(f'[PASS] Database={db}; entity={args.entity}; CSV={len(rows)}; existing IDs={len(existing)}; new IDs={len(rows)-len(existing)}')
                if not args.apply:
                    print('[PASS] DRY RUN: no database records modified. Use --apply only after reviewing the preview.')
                else:
                    batch_id = f'STEP40D-{args.entity.upper()}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}'
                    cur.execute('''INSERT INTO audit.etl_runs (pipeline_name,batch_id,run_status,rows_read,rows_inserted,rows_rejected)
                                   VALUES (%s,%s,'Running',%s,0,0) RETURNING run_id''',
                                ('Step40D_Incremental_Master_Load',batch_id,len(rows)))
                    run_id = cur.fetchone()[0]
                    columns = SCHEMAS[args.entity]
                    # ON CONFLICT DO NOTHING prevents duplicate-key insertion.
                    # RETURNING counts rows PostgreSQL actually inserted, not
                    # merely rows that appeared new during the initial preview.
                    query = sql.SQL('INSERT INTO {} ({}) VALUES %s ON CONFLICT ({}) DO NOTHING RETURNING {}').format(
                        table,sql.SQL(',').join(map(sql.Identifier,columns)),conflict_keys,conflict_keys)
                    values = [tuple(r[c] for c in columns) for r in rows]
                    # RETURNING counts actual inserted records, even under concurrent conflict.
                    inserted = execute_values(cur, query.as_string(conn), values, page_size=100, fetch=True)
                    count = len(inserted)
                    report['rows_inserted'] = count
                    report['rows_existing'] = len(rows)-count
                    # Mark success in the SAME transaction as the INSERT.
                    # A later error would roll back both business and success
                    # audit changes; Step 40E records failure independently.
                    cur.execute('''UPDATE audit.etl_runs SET run_status='Succeeded', finished_at=CURRENT_TIMESTAMP,
                                   rows_inserted=%s, error_message=NULL WHERE run_id=%s''', (count,run_id))
                    report['audit_run_id'] = run_id
                    print(f'[PASS] Applied: inserted={count}; skipped_existing={len(rows)-count}; audit run_id={run_id}')
            # context manager commits all inserts and audit status together; rolls back on error.
    
    except Exception as e:
        print(
            f'[FAIL] Transaction rolled back (if started): '
            f'{type(e).__name__}: {e}',
            file=sys.stderr
        )

        if args.apply:
            record_failed_run(
                pipeline_name='Step40D_Incremental_Master_Load',
                entity=args.entity,
                error=e,
                rows_read=len(rows)
            )

        raise SystemExit(1)
    # Save a local JSON execution report for reproducibility and review.
    # This file is written only after the database operation has succeeded.
    out = ROOT/'logs'/f'step40D_{args.entity}_{"apply" if args.apply else "dry_run"}.json'
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(f'Report: {out}')

if __name__ == '__main__': main()
