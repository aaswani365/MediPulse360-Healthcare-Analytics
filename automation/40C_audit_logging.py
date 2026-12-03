"""MediPulse360 Step 40C: safe audit integration smoke test.

Default: read-only schema inspection. --write-smoke-test creates one audit row,
then marks it Succeeded, with zero data rows processed. No core tables are changed.
"""
import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env')
except ImportError:
    pass


def connect():
    import psycopg2
    from urllib.parse import urlparse
    url = os.getenv('DATABASE_URL')
    if url:
        return psycopg2.connect(url, connect_timeout=10)
    return psycopg2.connect(
        host=os.getenv('DB_HOST', os.getenv('PGHOST', 'localhost')),
        port=os.getenv('DB_PORT', os.getenv('PGPORT', '5432')),
        dbname=os.getenv('DB_NAME', os.getenv('PGDATABASE', 'medipulse360_db')),
        user=os.getenv('DB_USER', os.getenv('PGUSER', 'postgres')),
        password=os.getenv('DB_PASSWORD', os.getenv('PGPASSWORD')),
        connect_timeout=10,
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--write-smoke-test', action='store_true', help='Explicitly create and complete one zero-row audit entry')
    args = p.parse_args()
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT current_database()')
            database = cur.fetchone()[0]
            if database != 'medipulse360_db':
                raise RuntimeError(f'Wrong database: {database}')
            cur.execute("""SELECT column_name FROM information_schema.columns
                WHERE table_schema='audit' AND table_name='etl_runs'""")
            columns = {r[0] for r in cur.fetchall()}
            required = {'run_id', 'pipeline_name', 'batch_id', 'started_at', 'finished_at',
                        'run_status', 'rows_read', 'rows_inserted', 'rows_rejected', 'error_message'}
            if not required.issubset(columns):
                raise RuntimeError(f'Missing audit columns: {required - columns}')
            print('[PASS] Correct database and audit.etl_runs columns')
            if not args.write_smoke_test:
                print('[PASS] READ ONLY. No audit rows or core data modified.')
                print('To create one audit test record: add --write-smoke-test')
                return
            cur.execute("""INSERT INTO audit.etl_runs
                (pipeline_name, batch_id, run_status, rows_read, rows_inserted, rows_rejected)
                VALUES (%s, %s, 'Running', 0, 0, 0)
                RETURNING run_id""", ('Step40C_Audit_Smoke_Test', 'STEP40C-SMOKE'))
            run_id = cur.fetchone()[0]
            cur.execute("""UPDATE audit.etl_runs
                SET run_status='Succeeded', finished_at=CURRENT_TIMESTAMP,
                    error_message=NULL
                WHERE run_id=%s AND run_status='Running'""", (run_id,))
            if cur.rowcount != 1:
                raise RuntimeError('Audit completion update failed')
            print(f'[PASS] Audit smoke test run_id={run_id}, status=Succeeded, rows_inserted=0')
            print('Core tables and existing audit records were not changed.')

if __name__ == '__main__':
    main()
