"""MediPulse360 Step 35 — atomic, insert-only 2024/2025 historical backfill.

Requires: python -m pip install 'psycopg[binary]'
Dry run (ROLLBACK): python scripts/35_load_historical_data.py --input data/historical
Commit: python scripts/35_load_historical_data.py --input data/historical --commit
Connection via PGHOST, PGPORT, PGDATABASE (default medipulse360_db), PGUSER, PGPASSWORD.
Run Step 33 and Step 34 before this script. Never run on an unbacked-up database.
"""
import argparse
import csv
import json
import os
from pathlib import Path
from getpass import getpass
from datetime import datetime, timezone

try:
    import psycopg
    from psycopg import sql
except ImportError as exc:
    raise SystemExit("Install dependency: python -m pip install 'psycopg[binary]'") from exc

SPECS = {
    'appointments': ('appointment_id', 30000, 40000),
    'treatments': ('treatment_id', 21000, 28000),
    'billing': ('bill_id', 21000, 28000),
    'payment_transactions': ('transaction_id', 21000, 28000),
    'patient_feedback': ('feedback_id', 13043, 17395),
    'doctor_schedules': ('schedule_id', 23222, 28434),
}
ORDER = list(SPECS)
TOTAL = sum(a+b for _,a,b in SPECS.values())
BATCH = 'HIST-2024-2025-BACKFILL-V1'


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def scalar(cur, statement, params=None):
    cur.execute(statement, params)
    return cur.fetchone()[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', default='data/historical', type=Path)
    parser.add_argument('--commit', action='store_true', help='Persist inserts; without this flag always roll back')
    parser.add_argument('--host', default=os.getenv('PGHOST', 'localhost'))
    parser.add_argument('--port', default=os.getenv('PGPORT', '5432'))
    parser.add_argument('--database', default=os.getenv('PGDATABASE', 'medipulse360_db'))
    parser.add_argument('--user', default=os.getenv('PGUSER', 'postgres'))
    args = parser.parse_args()
    ensure(args.database == 'medipulse360_db', 'Refusing non-project database; expected medipulse360_db')
    ensure((args.input / 'validation_report.json').is_file(), 'Step 33 validation_report.json missing')
    report = json.loads((args.input / 'validation_report.json').read_text(encoding='utf-8'))
    # Do not assume a particular report JSON structure; staging validates counts and database constraints.
    print('Step 33 report found; checking original CSVs again in PostgreSQL staging.')
    files = {}
    headers = {}
    for year in (2024, 2025):
        folder = args.input / str(year)
        manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        ensure(manifest['year'] == year and manifest['counts']['appointments'] == (30000 if year == 2024 else 40000), f'Unexpected {year} manifest')
        for entity, (_, n24, n25) in SPECS.items():
            path = folder / f'{entity}_historical_{year}.csv'
            ensure(path.is_file(), f'Missing {path}')
            with path.open(newline='', encoding='utf-8-sig') as f:
                reader = csv.reader(f)
                header = next(reader)
                ensure(len(header) == len(set(header)), f'Duplicate headers: {path}')
                count = sum(1 for _ in reader)
            expected = n24 if year == 2024 else n25
            ensure(count == expected == manifest['counts'][entity], f'{path}: expected {expected}, found {count}')
            if entity in headers:
                ensure(headers[entity] == header, f'Header differs by year: {entity}')
            headers[entity] = header
            files[entity, year] = path
    password = os.getenv('PGPASSWORD') or os.getenv('DB_PASSWORD') or getpass('PostgreSQL password: ')
    conn = psycopg.connect(host=args.host, port=args.port, dbname=args.database, user=args.user, password=password, connect_timeout=15)
    try:
        with conn.cursor() as cur:
            cur.execute('BEGIN')
            cur.execute('SET LOCAL lock_timeout = \'10s\'')
            cur.execute('SET LOCAL statement_timeout = \'180s\'')
            cur.execute('SELECT pg_advisory_xact_lock(36020242025)')
            ensure(scalar(cur, 'SELECT current_database()') == 'medipulse360_db', 'Database mismatch')
            ensure(scalar(cur, "SELECT COUNT(*) FROM audit.record_provenance WHERE generation_batch_id=%s", (BATCH,)) == 0, 'Batch already exists in provenance')
            baseline = {}
            for entity in ORDER:
                baseline[entity] = scalar(cur, sql.SQL('SELECT COUNT(*) FROM core.{}').format(sql.Identifier(entity)))
            ensure(baseline == {'appointments':50000,'treatments':35000,'billing':35000,'payment_transactions':34800,'patient_feedback':21654,'doctor_schedules':29457}, f'Unexpected baseline: {baseline}; STOP and revalidate')
            for entity, (pk, _, _) in SPECS.items():
                columns = headers[entity]
                cur.execute('SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND table_name=%s', ('core', entity))
                valid_cols = {r[0] for r in cur.fetchall()}
                ensure(set(columns) <= valid_cols, f'Invalid destination columns: {entity}')
                cur.execute(sql.SQL('CREATE TEMP TABLE {} (LIKE core.{} INCLUDING DEFAULTS) ON COMMIT DROP').format(sql.Identifier('stage_'+entity), sql.Identifier(entity)))
                for year in (2024, 2025):
                    stmt = sql.SQL('COPY {} ({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)').format(
                        sql.Identifier('stage_'+entity), sql.SQL(',').join(map(sql.Identifier, columns)))
                    with cur.copy(stmt) as copy, files[entity, year].open('rb') as f:
                        while chunk := f.read(1024*1024):
                            copy.write(chunk)
                n = scalar(cur, sql.SQL('SELECT COUNT(*) FROM {}').format(sql.Identifier('stage_'+entity)))
                ensure(n == SPECS[entity][1]+SPECS[entity][2], f'{entity}: stage count {n}')
                duplicates = scalar(cur, sql.SQL('SELECT COUNT(*) FROM (SELECT {} FROM {} GROUP BY {} HAVING COUNT(*)>1) d').format(sql.Identifier(pk), sql.Identifier('stage_'+entity), sql.Identifier(pk)))
                ensure(duplicates == 0, f'{entity}: duplicate IDs')
                collisions = scalar(cur, sql.SQL('SELECT COUNT(*) FROM {} s JOIN core.{} t USING ({})').format(sql.Identifier('stage_'+entity), sql.Identifier(entity), sql.Identifier(pk)))
                ensure(collisions == 0, f'{entity}: {collisions} existing database ID collisions')
                prefix_errors = scalar(cur, sql.SQL("SELECT COUNT(*) FROM {} WHERE {} NOT LIKE 'H24-%' AND {} NOT LIKE 'H25-%'").format(sql.Identifier('stage_'+entity), sql.Identifier(pk), sql.Identifier(pk)))
                ensure(prefix_errors == 0, f'{entity}: invalid historical ID prefix')
                print(f'  STAGED {entity}: {n:,}; duplicates=0; live ID collisions=0')
            # Cross-table and master checks on staging, independent of Step 33.
            checks = {
                'appointment patient FK': 'SELECT COUNT(*) FROM stage_appointments a LEFT JOIN core.patients p USING(patient_id) WHERE p.patient_id IS NULL',
                'appointment doctor FK': 'SELECT COUNT(*) FROM stage_appointments a LEFT JOIN core.doctors d USING(doctor_id) WHERE d.doctor_id IS NULL',
                'appointment registration': 'SELECT COUNT(*) FROM stage_appointments a JOIN core.patients p USING(patient_id) WHERE a.appointment_date < p.registration_date',
                'appointment statuses/dates': "SELECT COUNT(*) FROM stage_appointments WHERE status NOT IN ('Completed','Cancelled','No-show') OR appointment_date < DATE '2024-01-01' OR appointment_date >= DATE '2026-01-01' OR appointment_date IS NULL",
                'appointment year vs ID': "SELECT COUNT(*) FROM stage_appointments WHERE (appointment_id LIKE 'H24-%' AND EXTRACT(YEAR FROM appointment_date) <> 2024) OR (appointment_id LIKE 'H25-%' AND EXTRACT(YEAR FROM appointment_date) <> 2025)",
                'appointment doctor time duplicates': 'SELECT COUNT(*) FROM (SELECT doctor_id, appointment_date, appointment_time FROM stage_appointments GROUP BY 1,2,3 HAVING COUNT(*)>1) x',
                'appointment doctor time existing': 'SELECT COUNT(*) FROM stage_appointments a JOIN core.appointments b USING (doctor_id, appointment_date, appointment_time)',
                'treatment appointment FK': 'SELECT COUNT(*) FROM stage_treatments t LEFT JOIN stage_appointments a USING(appointment_id) WHERE a.appointment_id IS NULL',
                'treatment status/year': "SELECT COUNT(*) FROM stage_treatments t JOIN stage_appointments a USING(appointment_id) WHERE a.status <> 'Completed' OR t.treatment_date <> a.appointment_date",
                'billing treatment FK': 'SELECT COUNT(*) FROM stage_billing b LEFT JOIN stage_treatments t USING(treatment_id) WHERE t.treatment_id IS NULL',
                'billing patient/year': 'SELECT COUNT(*) FROM stage_billing b JOIN stage_treatments t USING(treatment_id) JOIN stage_appointments a USING(appointment_id) WHERE b.patient_id <> a.patient_id OR b.bill_date <> a.appointment_date',
                'billing statuses': "SELECT COUNT(*) FROM stage_billing WHERE payment_status NOT IN ('Paid','Failed') OR amount IS NULL OR amount < 0",
                'transaction bill FK': 'SELECT COUNT(*) FROM stage_payment_transactions t LEFT JOIN stage_billing b USING(bill_id) WHERE b.bill_id IS NULL',
                'transaction payment mismatch': "SELECT COUNT(*) FROM stage_payment_transactions t JOIN stage_billing b USING(bill_id) WHERE (b.payment_status='Paid' AND t.transaction_status<>'Successful') OR (b.payment_status='Failed' AND t.transaction_status<>'Failed') OR t.transaction_amount<>b.amount OR (t.transaction_at AT TIME ZONE 'Asia/Kolkata')::date <> b.bill_date",
                'transaction status/source': "SELECT COUNT(*) FROM stage_payment_transactions WHERE transaction_status NOT IN ('Successful','Failed') OR source_type<>'Synthetic'",
                'feedback appointment FK': 'SELECT COUNT(*) FROM stage_patient_feedback f LEFT JOIN stage_appointments a USING(appointment_id) WHERE a.appointment_id IS NULL',
                'feedback patient/year': "SELECT COUNT(*) FROM stage_patient_feedback f JOIN stage_appointments a USING(appointment_id) WHERE f.patient_id<>a.patient_id OR a.status<>'Completed' OR (f.submitted_at AT TIME ZONE 'Asia/Kolkata')::date<>a.appointment_date OR f.rating NOT BETWEEN 1 AND 5 OR f.source_type<>'Synthetic'",
                'schedule doctor FK': 'SELECT COUNT(*) FROM stage_doctor_schedules s LEFT JOIN core.doctors d USING(doctor_id) WHERE d.doctor_id IS NULL',
                'schedule department FK': 'SELECT COUNT(*) FROM stage_doctor_schedules s LEFT JOIN core.departments d USING(department_id) WHERE d.department_id IS NULL',
                'schedule date/status': "SELECT COUNT(*) FROM stage_doctor_schedules WHERE schedule_date < DATE '2024-01-01' OR schedule_date >= DATE '2026-01-01' OR schedule_status<>'Available' OR source_type<>'Synthetic' OR end_time<=start_time",
                'appointment schedule coverage': "SELECT COUNT(*) FROM stage_appointments a WHERE NOT EXISTS (SELECT 1 FROM stage_doctor_schedules s WHERE s.doctor_id=a.doctor_id AND s.schedule_date=a.appointment_date AND s.schedule_status='Available' AND a.appointment_time>=s.start_time AND a.appointment_time<s.end_time)",
                'duplicate schedule doctor/day': 'SELECT COUNT(*) FROM (SELECT doctor_id,schedule_date FROM stage_doctor_schedules GROUP BY 1,2 HAVING COUNT(*)>1) x',
            }
            for name, query in checks.items():
                issues = scalar(cur, query)
                ensure(issues == 0, f'FAILED {name}: {issues} issues')
            print(f'  PASS: {len(checks)} cross-table/master validations')
            # Capture row counts by 2023 and 2026 before and after, for tables with date columns.
            protected = {}
            for entity, datecol in [('appointments','appointment_date'),('treatments','treatment_date'),('billing','bill_date'),('doctor_schedules','schedule_date')]:
                for year in (2023, 2026):
                    protected[entity,year] = scalar(cur, sql.SQL('SELECT COUNT(*) FROM core.{} WHERE EXTRACT(YEAR FROM {})=%s').format(sql.Identifier(entity),sql.Identifier(datecol)), (year,))
            cur.execute('INSERT INTO audit.etl_runs (pipeline_name,batch_id,run_status,rows_read,rows_inserted,rows_rejected) VALUES (%s,%s,%s,%s,%s,%s) RETURNING run_id', ('Historical CSV Backfill 2024-2025', BATCH, 'Running', TOTAL, 0, 0))
            run_id = cur.fetchone()[0]
            for entity, (pk, _, _) in SPECS.items():
                cols = headers[entity]
                cur.execute(sql.SQL('INSERT INTO core.{} ({}) SELECT {} FROM {}').format(sql.Identifier(entity), sql.SQL(',').join(map(sql.Identifier,cols)), sql.SQL(',').join(map(sql.Identifier,cols)), sql.Identifier('stage_'+entity)))
                ensure(cur.rowcount == SPECS[entity][1]+SPECS[entity][2], f'{entity}: unexpected inserted count')
                cur.execute(sql.SQL("INSERT INTO audit.record_provenance (entity_name,record_id,source_type,source_dataset,generation_batch_id) SELECT %s,{},'Synthetic',CASE WHEN {} LIKE 'H24-%%' THEN %s ELSE %s END,%s FROM {}").format(sql.Identifier(pk),sql.Identifier(pk),sql.Identifier('stage_'+entity)), (entity, f'historical_2024/{entity}.csv',f'historical_2025/{entity}.csv',BATCH))
                print(f'  INSERTED {entity}: {SPECS[entity][1]+SPECS[entity][2]:,}')
            for entity in ORDER:
                ensure(scalar(cur, sql.SQL('SELECT COUNT(*) FROM core.{}').format(sql.Identifier(entity))) == baseline[entity]+SPECS[entity][1]+SPECS[entity][2], f'{entity}: post-insert count mismatch')
            for (entity,year), count in protected.items():
                datecol = dict(appointments='appointment_date',treatments='treatment_date',billing='bill_date',doctor_schedules='schedule_date')[entity]
                after = scalar(cur, sql.SQL('SELECT COUNT(*) FROM core.{} WHERE EXTRACT(YEAR FROM {})=%s').format(sql.Identifier(entity),sql.Identifier(datecol)), (year,))
                ensure(count == after, f'Protected {entity} {year} count changed')
            ensure(scalar(cur, 'SELECT COUNT(*) FROM audit.record_provenance WHERE generation_batch_id=%s',(BATCH,)) == TOTAL, 'Provenance total mismatch')
            cur.execute("UPDATE audit.etl_runs SET run_status='Succeeded',finished_at=clock_timestamp(),rows_inserted=%s WHERE run_id=%s",(TOTAL,run_id))
            if args.commit:
                conn.commit()
                print(f'COMMITTED: {TOTAL:,} rows, provenance recorded, audit run ID {run_id}')
            else:
                conn.rollback()
                print(f'DRY RUN PASS: {TOTAL:,} rows inserted and verified, then ROLLED BACK. No changes saved.')
                print('To commit, rerun with --commit after reviewing this output.')
    except Exception:
        conn.rollback()
        print('IMPORT FAILED: transaction rolled back. No partial historical import committed.')
        raise
    finally:
        conn.close()

if __name__ == '__main__':
    main()
