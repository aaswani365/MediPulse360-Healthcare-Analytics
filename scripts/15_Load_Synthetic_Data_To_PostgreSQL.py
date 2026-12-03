"""MediPulse 360 — guarded, atomic synthetic CSV import.
Run from project root: python scripts/15_Load_Synthetic_Data_To_PostgreSQL.py
Install: pip install pandas sqlalchemy 'psycopg[binary]' python-dotenv
Configure .env locally; never commit it.
"""
from __future__ import annotations
import os
import sys
import argparse
from datetime import datetime, timezone
from pathlib import Path
from decimal import Decimal
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text, URL, Date, Time, DateTime, Integer, SmallInteger, Numeric

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / '.env')
DATA = ROOT / 'data' / 'synthetic'
EXPECTED = {'patients':14950,'doctors':140,'appointments':49800,'treatments':34800,'billing':34800,'doctor_schedules':29457,'payment_transactions':34800,'patient_feedback':21654}
KEYS = {'patients':'patient_id','doctors':'doctor_id','appointments':'appointment_id','treatments':'treatment_id','billing':'bill_id','doctor_schedules':'schedule_id','payment_transactions':'transaction_id','patient_feedback':'feedback_id'}
ORDER = list(EXPECTED)
FIELDS = {
 'patients':['patient_id','first_name','last_name','gender','date_of_birth','contact_number','address','registration_date','insurance_provider','insurance_number','email'],
 'doctors':['doctor_id','first_name','last_name','specialization','phone_number','years_experience','hospital_branch','email'],
 'appointments':['appointment_id','patient_id','doctor_id','appointment_date','appointment_time','reason_for_visit','status'],
 'treatments':['treatment_id','appointment_id','treatment_type','description','cost','treatment_date'],
 'billing':['bill_id','patient_id','treatment_id','bill_date','amount','payment_method','payment_status'],
 'doctor_schedules':['schedule_id','doctor_id','department_id','schedule_date','start_time','end_time','slot_minutes','schedule_status','source_type'],
 'payment_transactions':['transaction_id','bill_id','transaction_at','transaction_amount','payment_method','transaction_status','gateway_reference','failure_reason','source_type'],
 'patient_feedback':['feedback_id','appointment_id','patient_id','rating','feedback_category','comments','submitted_at','source_type']
}


# Match pandas values and SQLAlchemy bind types to PostgreSQL column types.
COLUMN_TYPES = {
    'patients': {'date_of_birth': Date(), 'registration_date': Date()},
    'doctors': {'years_experience': Integer()},
    'appointments': {'appointment_date': Date(), 'appointment_time': Time()},
    'treatments': {'cost': Numeric(12, 2), 'treatment_date': Date()},
    'billing': {'bill_date': Date(), 'amount': Numeric(12, 2)},
    'doctor_schedules': {'schedule_date': Date(), 'start_time': Time(),
                         'end_time': Time(), 'slot_minutes': Integer()},
    'payment_transactions': {'transaction_at': DateTime(timezone=True),
                             'transaction_amount': Numeric(12, 2)},
    'patient_feedback': {'rating': SmallInteger(), 'submitted_at': DateTime(timezone=True)},
}

def typed_frame(table, frame):
    df = frame[FIELDS[table]].copy()
    for column, sqltype in COLUMN_TYPES.get(table, {}).items():
        values = df[column].replace('', None)
        if isinstance(sqltype, DateTime):
            converted = pd.to_datetime(values, errors='raise', utc=True)
            df[column] = converted.map(lambda x: x.to_pydatetime() if pd.notna(x) else None).astype(object)
        elif isinstance(sqltype, Date):
            df[column] = pd.to_datetime(values, errors='raise').dt.date
        elif isinstance(sqltype, Time):
            df[column] = values.map(lambda x: datetime.strptime(str(x), '%H:%M:%S').time() if x is not None and len(str(x)) == 8 else (datetime.strptime(str(x), '%H:%M').time() if x is not None else None))
        elif isinstance(sqltype, (Integer, SmallInteger)):
            df[column] = pd.to_numeric(values, errors='raise').astype('Int64')
        elif isinstance(sqltype, Numeric):
            df[column] = values.map(lambda x: Decimal(str(x)) if x is not None else None)
    # Convert pandas missing markers and blank optional strings into SQL NULLs.
    df = df.astype(object).where(pd.notna(df), None)
    return df.map(lambda x: None if isinstance(x, str) and x == '' else x)

def load_csvs():
    frames = {}
    for table in ORDER:
        path = DATA / f'{table}_synthetic.csv'
        if not path.is_file(): raise RuntimeError(f'Missing CSV: {path}')
        df = pd.read_csv(path, dtype='string', keep_default_na=False)
        if len(df) != EXPECTED[table]: raise RuntimeError(f'{table}: expected {EXPECTED[table]}, got {len(df)}')
        missing = set(FIELDS[table]) - set(df.columns)
        if missing: raise RuntimeError(f'{table}: missing columns {sorted(missing)}')
        if df[KEYS[table]].duplicated().any(): raise RuntimeError(f'{table}: duplicate IDs')
        frames[table] = df
    return frames

def main():
    parser = argparse.ArgumentParser(description='MediPulse 360 controlled synthetic PostgreSQL import')
    parser.add_argument('--import', dest='do_import', action='store_true', help='Explicitly authorize the database import (default: preflight only)')
    args = parser.parse_args()
    print('MediPulse 360 | STEP 15 DATABASE IMPORT')
    print('Project:', ROOT)
    print('Mode:', 'IMPORT' if args.do_import else 'PREFLIGHT ONLY')
    frames = load_csvs()
    password = os.getenv('PGPASSWORD') or os.getenv('DB_PASSWORD')
    if not password: raise RuntimeError('Set PGPASSWORD in local .env (never in source code)')
    url = URL.create('postgresql+psycopg', username=os.getenv('PGUSER','postgres'), password=password,
        host=os.getenv('PGHOST','localhost'), port=int(os.getenv('PGPORT','5432')),
        database=os.getenv('PGDATABASE','medipulse360_db'))
    engine = create_engine(url, pool_pre_ping=True)
    # A single transaction ensures rollback of all core rows and provenance if any step fails.
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL lock_timeout = '10s'"))
        conn.execute(text("SET LOCAL statement_timeout = '15min'"))
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('medipulse360_synthetic_import_v1'))"))
        if conn.execute(text('SELECT current_database()')).scalar() != 'medipulse360_db':
            raise RuntimeError('Unexpected target database')
        # Guard against any previous partial synthetic load, and preserve all existing rows.
        for table in ORDER:
            existing = conn.execute(text(f'SELECT count(*) FROM core.{table}')).scalar_one()
            baseline = {'patients':50,'doctors':10,'appointments':200,'treatments':200,'billing':200,'doctor_schedules':0,'payment_transactions':0,'patient_feedback':0}[table]
            if existing != baseline:
                raise RuntimeError(f'core.{table}: {existing} rows, expected pre-import baseline {baseline}. Import aborted.')
            ids = frames[table][KEYS[table]].tolist()
            # Prefix checks are supplemented by DB uniqueness constraints at insertion.
            if any(not str(x).strip() for x in ids): raise RuntimeError(f'{table}: blank ID')
        if conn.execute(text('SELECT count(*) FROM core.departments')).scalar_one() != 12:
            raise RuntimeError('Expected 12 departments')
        if conn.execute(text('SELECT count(*) FROM core.doctor_departments')).scalar_one() != 10:
            raise RuntimeError('Expected 10 original doctor-department mappings')
        if conn.execute(text("SELECT count(*) FROM audit.record_provenance WHERE source_type='Original'")).scalar_one() != 660:
            raise RuntimeError('Original provenance baseline differs from 660')
        dept_rows = conn.execute(text('SELECT department_id, department_name FROM core.departments')).all()
        dept_map = {name.strip().casefold(): did for did,name in dept_rows}
        mapping = []
        for rec in frames['doctors'][['doctor_id','specialization']].to_dict('records'):
            specialty = str(rec['specialization']).strip().casefold()
            if specialty not in dept_map: raise RuntimeError(f'No department for specialization {rec["specialization"]}')
            mapping.append({'doctor_id':str(rec['doctor_id']), 'department_id':dept_map[specialty]})
        # Check existing provenance before changing any rows.
        if conn.execute(text('SELECT count(*) FROM audit.record_provenance')).scalar_one() != 682:
            raise RuntimeError('Provenance baseline differs from 682; investigate before import')
        if len({m['doctor_id'] for m in mapping}) != 140:
            raise RuntimeError('Synthetic doctor mappings are not unique')
        # Confirm schedule departments agree with doctor specialization-derived mappings.
        schedule_pairs = frames['doctor_schedules'][['doctor_id','department_id']].drop_duplicates()
        expected_mapping = {m['doctor_id']: str(m['department_id']) for m in mapping}
        bad_schedules = schedule_pairs.apply(lambda r: expected_mapping.get(str(r['doctor_id'])) != str(r['department_id']), axis=1)
        if bad_schedules.any():
            raise RuntimeError(f'Schedule department mismatches: {int(bad_schedules.sum())}')
        # Validate every CSV's typed conversion before opening the write phase.
        for table in ORDER:
            typed_frame(table, frames[table])
        print('Typed column conversion passed for all 8 datasets.')
        if not args.do_import:
            print('PREFLIGHT PASSED — no rows inserted. To authorize import, rerun with --import')
            return
        # Use the existing database-generated audit run ID.
        batch_id = 'synthetic_initial_2026_v1'
        run_id = conn.execute(text('''INSERT INTO audit.etl_runs
            (pipeline_name,batch_id,started_at,run_status,rows_read,rows_inserted,rows_rejected)
            VALUES ('medipulse360_synthetic_initial_load',:batch_id,CURRENT_TIMESTAMP,'Running',:rows_read,0,0)
            RETURNING run_id'''),
            {'batch_id':batch_id,'rows_read':sum(EXPECTED.values())}).scalar_one()
        print(f'  ETL audit run_id assigned by PostgreSQL: {run_id}')
        print('Preflight passed. Importing in one transaction...')
        for table in ORDER:
            # to_sql participates in the outer SQLAlchemy transaction via this Connection.
            df = typed_frame(table, frames[table])
            for start in range(0, len(df), 2000):
                df.iloc[start:start+2000].to_sql(table, con=conn, schema='core', if_exists='append', index=False, dtype=COLUMN_TYPES.get(table, {}), method=None, chunksize=1000)
            print(f'  Loaded core.{table}: {len(df):,}')
        conn.execute(text('''INSERT INTO core.doctor_departments
            (doctor_id,department_id,is_primary,assigned_from)
            VALUES (:doctor_id,:department_id,true,NULL)'''), mapping)
        print('  Mapped synthetic doctors:', len(mapping))
        # Provenance composite mapping ID uses doctor_id|department_id.
        prov = []
        for table in ORDER:
            for value in frames[table][KEYS[table]]:
                prov.append({'entity_name':table, 'record_id':str(value), 'source_dataset':f'{table}_synthetic.csv', 'batch_id':batch_id})
        for m in mapping:
            prov.append({'entity_name':'doctor_departments', 'record_id':f"{m['doctor_id']}|{m['department_id']}", 'source_dataset':'synthetic_doctor_specialization_mapping', 'batch_id':batch_id})
        for start in range(0,len(prov),2000):
            conn.execute(text('''INSERT INTO audit.record_provenance
                (entity_name,record_id,source_type,source_dataset,generation_batch_id)
                VALUES (:entity_name,:record_id,'Synthetic',:source_dataset,:batch_id)'''), prov[start:start+2000])
        print('  Registered provenance:',len(prov))
        for table in ORDER:
            actual = conn.execute(text(f'SELECT count(*) FROM core.{table}')).scalar_one()
            baseline = {'patients':50,'doctors':10,'appointments':200,'treatments':200,'billing':200,'doctor_schedules':0,'payment_transactions':0,'patient_feedback':0}[table]
            if actual != baseline+EXPECTED[table]: raise RuntimeError(f'Post-load count mismatch: {table}: {actual}')
        if conn.execute(text('SELECT count(*) FROM core.doctor_departments')).scalar_one() != 150:
            raise RuntimeError('Doctor department mapping count mismatch')
        prov_count = conn.execute(text("SELECT count(*) FROM audit.record_provenance WHERE generation_batch_id=:batch"), {'batch':batch_id}).scalar_one()
        if prov_count != sum(EXPECTED.values()) + 140:
            raise RuntimeError(f'Provenance count mismatch: {prov_count}')
        conn.execute(text('''UPDATE audit.etl_runs SET finished_at=CURRENT_TIMESTAMP,
            run_status='Succeeded',rows_inserted=:rows_inserted
            WHERE run_id=:run_id'''),
            {'rows_inserted':sum(EXPECTED.values()) + 140,'run_id':run_id})
        print('Post-load counts, provenance and ETL audit verified; committing transaction.')
    print('SUCCESS: synthetic import committed. Original data preserved.')
    print('NEXT: perform independent post-import SQL checks.')

if __name__ == '__main__':
    try: main()
    except Exception as exc:
        print('IMPORT FAILED — transaction rolled back:',exc, file=sys.stderr)
        sys.exit(1)
