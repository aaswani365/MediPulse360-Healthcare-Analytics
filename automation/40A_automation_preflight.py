"""MediPulse360 Step 40A: READ-ONLY automation preflight.
Run from project root: python automation/40A_automation_preflight.py
Requires psycopg (v3), python-dotenv. Never loads or modifies records.
"""
from __future__ import annotations
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
try:
    import psycopg
    from dotenv import load_dotenv
except ImportError:
    sys.exit("Install dependencies in your venv: python -m pip install 'psycopg[binary]' python-dotenv")
load_dotenv(ROOT / '.env')

EXPECTED = {
    'appointments': 120000,
    'treatments': 84000,
    'billing': 84000,
    'payment_transactions': 83800,
    'patient_feedback': 52092,
    'doctor_schedules': 81113,
    'patients': 15000,
    'doctors': 150,
    'departments': 12,
    'doctor_departments': 150,
}
REQUIRED_FILES = [
    'scripts/15_Load_Synthetic_Data_To_PostgreSQL.py',
    'scripts/35_load_historical_data.py',
    'scripts/36_post_import_historical_validation.sql',
    'scripts/39_financial_kpi_reconciliation.sql',
    'sql/17_Create_Analytics_Layer.sql',
    'sql/19_Prepare_PowerBI_Data_Model.sql',
    'data/historical/2024/manifest.json',
    'data/historical/2025/manifest.json',
    'data/historical/step39_financial_validation_results.txt',
]

def main() -> int:
    checks = []
    def check(name: str, ok: bool, detail: str = ''):
        checks.append({'check': name, 'status': 'PASS' if ok else 'FAIL', 'detail': detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f' — {detail}' if detail else ''))

    print('MediPulse360 | Step 40A | READ-ONLY preflight')
    print('Root:', ROOT)
    for rel in REQUIRED_FILES:
        check('file: ' + rel, (ROOT / rel).is_file())
    db = os.getenv('PGDATABASE', 'medipulse360_db')
    check('Target database name', db == 'medipulse360_db', db)
    password = os.getenv('PGPASSWORD') or os.getenv('DB_PASSWORD')
    check('Database password configured', bool(password), 'value not displayed')
    if db == 'medipulse360_db' and password:
        try:
            with psycopg.connect(host=os.getenv('PGHOST', 'localhost'),
                                 port=os.getenv('PGPORT', '5432'),
                                 dbname=db, user=os.getenv('PGUSER', 'postgres'),
                                 password=password, connect_timeout=10) as conn:
                with conn.cursor() as cur:
                    cur.execute('BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                    cur.execute("SET LOCAL statement_timeout = '30s'")
                    cur.execute('SELECT current_database()')
                    check('Connected to correct database', cur.fetchone()[0] == 'medipulse360_db')
                    # Step 40F: reconcile immutable baseline counts with
                    # successful Step 40D incremental insert audit totals.
                    # This does not modify the baseline or database records.
                    cur.execute(
                        '''SELECT batch_id, rows_inserted
                           FROM audit.etl_runs
                           WHERE pipeline_name = %s
                             AND run_status = %s''',
                        ('Step40D_Incremental_Master_Load', 'Succeeded')
                    )
                    incremental = {table: 0 for table in EXPECTED}
                    prefix = 'STEP40D-'

                    for batch_id, inserted in cur.fetchall():
                        if not batch_id or not batch_id.startswith(prefix):
                            raise ValueError(f'Unexpected Step40D batch ID: {batch_id}')
                        suffix = batch_id[len(prefix):]
                        entity, separator, timestamp = suffix.rpartition('-')
                        table = entity.lower()
                        if not separator or table not in EXPECTED:
                            raise ValueError(f'Unknown incremental entity: {batch_id}')
                        if inserted is None or inserted < 0:
                            raise ValueError(f'Invalid audited insert count: {batch_id}')
                        incremental[table] += inserted

                    for table, baseline in EXPECTED.items():
                        # Table names come exclusively from the fixed allowlist.
                        cur.execute(f'SELECT COUNT(*) FROM core.{table}')
                        actual = cur.fetchone()[0]
                        expected = baseline + incremental[table]
                        check(
                            'core.' + table,
                            actual == expected,
                            f'actual={actual}; baseline={baseline}; '
                            f'audited_inserts={incremental[table]}; expected={expected}'
                        )
                    cur.execute("SELECT COUNT(*) FROM audit.etl_runs WHERE batch_id = %s AND run_status = %s",
                                ('HIST-2024-2025-BACKFILL-V1', 'Succeeded'))
                    check('Historical backfill audit', cur.fetchone()[0] >= 1)
                    cur.execute("SELECT COUNT(*) FROM audit.record_provenance WHERE generation_batch_id = %s",
                                ('HIST-2024-2025-BACKFILL-V1',))
                    provenance = cur.fetchone()[0]
                    check('Historical provenance count', provenance == 299094,
                          f'actual={provenance}; expected=299094')
                    conn.rollback()
        except Exception as exc:
            # Avoid leaking connection strings or credentials into logs.
            check('Database checks', False, type(exc).__name__ + ': see local console for investigation')
    else:
        check('Database checks', False, 'Skipped: database configuration incomplete')

    result = {
        'step': '40A', 'mode': 'READ_ONLY',
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'passed': sum(x['status'] == 'PASS' for x in checks),
        'failed': sum(x['status'] == 'FAIL' for x in checks),
        'checks': checks,
    }
    dest = ROOT / 'logs' / 'step40A_preflight_results.json'
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(f"\nSummary: {result['passed']} PASS / {result['failed']} FAIL")
    print('Saved:', dest)
    print('No database records were modified.')
    return 0 if result['failed'] == 0 else 1

if __name__ == '__main__':
    sys.exit(main())
