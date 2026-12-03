"""MediPulse 360 | Step 13: read-only synthetic CSV quality gate.
Run: python scripts/13_Validate_All_Synthetic_Datasets.py
Requires pandas. Does NOT connect to or modify PostgreSQL.
"""
from __future__ import annotations
from pathlib import Path
from decimal import Decimal, InvalidOperation
import sys
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data' / 'synthetic'
FILES = {
    'patients': ('patients_synthetic.csv', 14950, 'patient_id', 'SP'),
    'doctors': ('doctors_synthetic.csv', 140, 'doctor_id', 'SD'),
    'appointments': ('appointments_synthetic.csv', 49800, 'appointment_id', 'SA'),
    'treatments': ('treatments_synthetic.csv', 34800, 'treatment_id', 'ST'),
    'billing': ('billing_synthetic.csv', 34800, 'bill_id', 'SB'),
    'doctor_schedules': ('doctor_schedules_synthetic.csv', 29457, 'schedule_id', None),
    'payment_transactions': ('payment_transactions_synthetic.csv', 34800, 'transaction_id', 'STX'),
    'patient_feedback': ('patient_feedback_synthetic.csv', 21654, 'feedback_id', 'SF'),
}
REQUIRED = {
    'patients': ['patient_id','date_of_birth','registration_date','email'],
    'doctors': ['doctor_id','specialization','email'],
    'appointments': ['appointment_id','patient_id','doctor_id','appointment_date','appointment_time','status'],
    'treatments': ['treatment_id','appointment_id','treatment_date','cost'],
    'billing': ['bill_id','patient_id','treatment_id','bill_date','amount','payment_method','payment_status'],
    'doctor_schedules': ['schedule_id','doctor_id','department_id','schedule_date','start_time','end_time','slot_minutes','schedule_status','source_type'],
    'payment_transactions': ['transaction_id','bill_id','transaction_at','transaction_amount','payment_method','transaction_status','source_type'],
    'patient_feedback': ['feedback_id','appointment_id','patient_id','rating','submitted_at','source_type'],
}
DEPARTMENTS = dict(zip(['Dermatology','Oncology','Pediatrics','Cardiology','Neurology','Orthopedics','General Medicine','ENT','Gastroenterology','Pulmonology','Nephrology','Endocrinology'], [f'DEP{i:03d}' for i in range(1,13)]))
results = []

def check(label, condition, detail=''):
    ok = bool(condition)
    results.append((label, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} | {label}" + (f' | {detail}' if detail else ''))

def date_col(df, column, name):
    val = pd.to_datetime(df[column], errors='coerce')
    check(f'{name}.{column} dates parse', val.notna().all(), f'invalid={int(val.isna().sum())}')
    return val

def money(df, column, name):
    values = []
    for raw in df[column]:
        try:
            value = Decimal(str(raw))
            if not value.is_finite() or value <= 0 or value.as_tuple().exponent < -2:
                raise InvalidOperation
            values.append(value)
        except (InvalidOperation, ValueError):
            values.append(None)
    check(f'{name}.{column} positive currency <=2 decimals', all(x is not None for x in values))
    return values

def main():
    print('MediPulse 360 | STEP 13 CONSOLIDATED CSV VALIDATION')
    print('Read-only; no PostgreSQL connections or changes.\n')
    tables = {}
    for name, (filename, expected, pk, prefix) in FILES.items():
        path = DATA / filename
        if not path.is_file():
            check(f'{name} file exists', False, str(path))
            continue
        df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding='utf-8-sig')
        tables[name] = df
        check(f'{name} row count', len(df) == expected, f'actual={len(df):,}; expected={expected:,}')
        missing = sorted(set(REQUIRED[name]) - set(df.columns))
        check(f'{name} required columns', not missing, f'missing={missing}' if missing else '')
        if missing or pk not in df:
            continue
        check(f'{name} primary key present/unique', df[pk].str.strip().ne('').all() and df[pk].is_unique)
        if prefix:
            check(f'{name} synthetic ID prefix', df[pk].str.match(r'^'+prefix+r'\d+$').all())
    if len(tables) != len(FILES) or any(set(REQUIRED[n])-set(d.columns) for n,d in tables.items()):
        print('\nCannot run relational checks: missing input files or columns.')
        return 1
    p,d,a,t,b,s,x,f = (tables[n] for n in FILES)
    check('all synthetic records total', sum(map(len, tables.values())) == 220401,
          f'actual={sum(map(len, tables.values())):,}')
    # Foreign keys and cross-entity consistency
    check('appointments patient references', a.patient_id.isin(p.patient_id).all())
    check('appointments doctor references', a.doctor_id.isin(d.doctor_id).all())
    check('treatments appointment references', t.appointment_id.isin(a.appointment_id).all())
    check('billing treatment references', b.treatment_id.isin(t.treatment_id).all())
    check('billing patient references', b.patient_id.isin(p.patient_id).all())
    check('schedules doctor references', s.doctor_id.isin(d.doctor_id).all())
    check('payment transaction bill references', x.bill_id.isin(b.bill_id).all())
    check('feedback appointment references', f.appointment_id.isin(a.appointment_id).all())
    check('feedback patient references', f.patient_id.isin(p.patient_id).all())
    check('treatment appointments unique', t.appointment_id.is_unique)
    check('one transaction per synthetic bill', x.bill_id.is_unique and len(x)==len(b))
    check('one feedback per appointment', f.appointment_id.is_unique)
    check('doctor/date schedules unique', not s.duplicated(['doctor_id','schedule_date']).any())
    check('appointment doctor/date/time unique', not a.duplicated(['doctor_id','appointment_date','appointment_time']).any())
    check('appointment status valid', a.status.isin(['Completed','Cancelled','No-show']).all())
    completed = set(a.loc[a.status.eq('Completed'), 'appointment_id'])
    check('treatments only completed appointments', t.appointment_id.isin(completed).all())
    check('feedback only completed appointments', f.appointment_id.isin(completed).all())
    check('ratings are integers 1–5', f.rating.str.fullmatch('[1-5]').all())
    for name,df in [('doctor_schedules',s),('payment_transactions',x),('patient_feedback',f)]:
        check(f'{name} source_type Synthetic', df.source_type.eq('Synthetic').all())
    # Join integrity (many-to-one joins must preserve left row counts)
    tm = t.merge(a[['appointment_id','patient_id','appointment_date','appointment_time']],on='appointment_id',how='left',validate='many_to_one')
    bm = b.merge(tm[['treatment_id','patient_id','treatment_date','appointment_date']].rename(columns={'patient_id':'appointment_patient_id'}),on='treatment_id',how='left',validate='many_to_one')
    check('billing patient matches appointment patient', bm.patient_id.eq(bm.appointment_patient_id).all())
    fm = f.merge(a[['appointment_id','patient_id','appointment_date','appointment_time']].rename(columns={'patient_id':'appointment_patient_id'}),on='appointment_id',how='left',validate='many_to_one')
    check('feedback patient matches appointment patient', fm.patient_id.eq(fm.appointment_patient_id).all())
    # Date chronology
    pdob = date_col(p,'date_of_birth','patients')
    preg = date_col(p,'registration_date','patients')
    adate = date_col(a,'appointment_date','appointments')
    tdate = date_col(t,'treatment_date','treatments')
    bdate = date_col(b,'bill_date','billing')
    sdate = date_col(s,'schedule_date','doctor_schedules')
    check('patients DOB <= registration', (pdob <= preg).all())
    pmap = p.set_index('patient_id').registration_date
    reg = pd.to_datetime(a.patient_id.map(pmap),errors='coerce')
    check('appointments on/after patient registration', (adate >= reg).all())
    check('treatments on/after appointments', (tdate >= pd.to_datetime(tm.appointment_date,errors='coerce')).all())
    check('billing on/after treatment', (bdate >= pd.to_datetime(bm.treatment_date,errors='coerce')).all())
    check('billing on/after appointment', (bdate >= pd.to_datetime(bm.appointment_date,errors='coerce')).all())
    # Doctor schedule alignment: schedule contains every booked slot
    schedules = s.set_index(['doctor_id','schedule_date'])
    appointment_keys = pd.MultiIndex.from_frame(a[['doctor_id','appointment_date']].rename(columns={'appointment_date':'schedule_date'}))
    check('all appointments covered by doctor schedules', appointment_keys.isin(schedules.index).all())
    check('schedule department matches doctor specialization', s.department_id.eq(s.doctor_id.map(d.set_index('doctor_id').specialization.map(DEPARTMENTS))).all())
    check('schedule department IDs known', s.department_id.isin(DEPARTMENTS.values()).all())
    check('schedule status Available', s.schedule_status.eq('Available').all())
    check('schedule slot length 30', s.slot_minutes.eq('30').all())
    check('schedule start 08:00', pd.to_datetime(s.start_time,format='%H:%M:%S',errors='coerce').dt.hour.eq(8).all() and pd.to_datetime(s.start_time,format='%H:%M:%S',errors='coerce').dt.minute.eq(0).all())
    check('schedule end 16:00', pd.to_datetime(s.end_time,format='%H:%M:%S',errors='coerce').dt.hour.eq(16).all() and pd.to_datetime(s.end_time,format='%H:%M:%S',errors='coerce').dt.minute.eq(0).all())
    atime = pd.to_datetime(a.appointment_time,format='%H:%M:%S',errors='coerce')
    mins = atime.dt.hour*60 + atime.dt.minute
    check('appointments aligned to 08:00–15:30 half-hour slots', atime.notna().all() and ((mins-480)%30==0).all() and mins.between(480,930).all() and atime.dt.second.eq(0).all())
    # Currency/status reconciliation
    ba = money(b,'amount','billing')
    ta = money(t,'cost','treatments')
    xa = money(x,'transaction_amount','payment_transactions')
    if all(v is not None for v in ba+ta+xa):
        check('billing amounts match treatment costs', all(v==w for v,w in zip(ba,tm.set_index('treatment_id').loc[b.treatment_id,'cost'].map(Decimal))))
        bill_amount_map = dict(zip(b.bill_id,ba))
        check('transaction amounts match bill amounts', all(v==bill_amount_map.get(i) for v,i in zip(xa,x.bill_id)))
        print('INFO | Total billed:',sum(ba),'| Collected:',sum(v for v,status in zip(xa,x.transaction_status) if status=='Successful'))
    check('billing payment statuses valid', b.payment_status.isin(['Paid','Pending','Failed']).all())
    check('transaction statuses valid', x.transaction_status.isin(['Successful','Pending','Failed']).all())
    expected_status = x.bill_id.map(b.set_index('bill_id').payment_status.map({'Paid':'Successful','Pending':'Pending','Failed':'Failed'}))
    check('transaction statuses reconcile to bills', x.transaction_status.eq(expected_status).all())
    check('transaction payment methods reconcile to bills', x.payment_method.eq(x.bill_id.map(b.set_index('bill_id').payment_method)).all())
    tx_dates = pd.to_datetime(x.transaction_at,utc=True,errors='coerce')
    fb_dates = pd.to_datetime(f.submitted_at,utc=True,errors='coerce')
    check('transaction timestamps parse', tx_dates.notna().all())
    check('feedback timestamps parse', fb_dates.notna().all())
    if tx_dates.notna().all():
        bill_for_tx = pd.to_datetime(x.bill_id.map(b.set_index('bill_id').bill_date),utc=True,errors='coerce')
        check('transaction timestamps on/after bill dates', (tx_dates >= bill_for_tx).all())
    if fb_dates.notna().all():
        appointment_local = pd.to_datetime(fm.appointment_date+' '+fm.appointment_time,errors='coerce').dt.tz_localize('Asia/Kolkata').dt.tz_convert('UTC')
        check('feedback submitted after appointment', (fb_dates > appointment_local).all())
    check('fictional patient emails', p.email.str.endswith('@example.com').all())
    check('fictional doctor emails', d.email.str.endswith('@example.com').all())
    passed = sum(ok for _,ok,_ in results)
    failed = len(results)-passed
    print(f'\nFINAL: {passed} PASS / {failed} FAIL / {len(results)} CHECKS')
    print('NOTE: This is CSV-only validation. Original-ID collisions and PostgreSQL constraints require database-side checks.')
    print('No PostgreSQL tables were modified.')
    return 0 if failed==0 else 1

if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print(f'FAIL | Validator exception: {type(exc).__name__}: {exc}')
        sys.exit(1)
