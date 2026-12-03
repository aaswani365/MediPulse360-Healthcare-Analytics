"""MediPulse360 historical 2024/2025 CSV backfill generator (NO DATABASE WRITES).

Python 3.10+; standard library only.

Export these queries from pgAdmin to UTF-8 CSV, with column headers:
  SELECT patient_id, registration_date FROM core.patients;
  SELECT doctor_id FROM core.doctors;
  SELECT doctor_id, department_id FROM core.doctor_departments;

Run from project root:
  python scripts/32_generate_historical_data.py \
    --patients data/exports/patients.csv \
    --doctors data/exports/doctors.csv \
    --mappings data/exports/doctor_departments.csv

Outputs CSVs under data/historical/2024 and data/historical/2025.
The generator refuses to overwrite an existing output directory unless --overwrite is set.
The loader (separate step) MUST validate collisions with live DB keys and business rules.
"""
import argparse
import csv
import json
import random
import shutil
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, time
from pathlib import Path
from zoneinfo import ZoneInfo

TARGETS = {2024: (21000, 5100, 3900), 2025: (28000, 6800, 5200)}
TREATMENTS = [
    ('Outpatient Consultation', 450, 1500), ('Diagnostic Assessment', 700, 3200),
    ('Laboratory Screening', 350, 2500), ('Minor Procedure', 1500, 8500),
    ('Follow-up Consultation', 300, 1000), ('Specialist Evaluation', 900, 4500),
    ('Imaging and Diagnostics', 1200, 7000), ('Therapeutic Session', 800, 4000),
]
METHODS = ['UPI', 'Credit Card', 'Debit Card', 'Cash', 'Insurance', 'Bank Transfer']
TZ = ZoneInfo('Asia/Kolkata')
HEADERS = {
 'appointments': ['appointment_id','patient_id','doctor_id','appointment_date','appointment_time','reason_for_visit','status'],
 'treatments': ['treatment_id','appointment_id','treatment_type','description','cost','treatment_date'],
 'billing': ['bill_id','patient_id','treatment_id','bill_date','amount','payment_method','payment_status'],
 'payment_transactions': ['transaction_id','bill_id','transaction_at','transaction_amount','payment_method','transaction_status','gateway_reference','failure_reason','source_type'],
 'patient_feedback': ['feedback_id','appointment_id','patient_id','rating','feedback_category','comments','submitted_at','source_type'],
 'doctor_schedules': ['schedule_id','doctor_id','department_id','schedule_date','start_time','end_time','slot_minutes','schedule_status','source_type'],
}

def read_csv(path, fields):
    with path.open(newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        missing = set(fields) - set(reader.fieldnames or [])
        if missing: raise ValueError(f'{path}: missing {sorted(missing)}')
        return list(reader)

def stamp(day, hour, minute):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=TZ).isoformat()

def generate(year, patients, doctors, mapping, out):
    rng = random.Random(360000 + year)
    end = date(year,12,31)
    days = [date(year,1,1) + timedelta(days=i) for i in range((end-date(year,1,1)).days+1)]
    # All appointment dates and all related events remain within the same year.
    eligible = {}
    for day in days:
        eligible[day] = [pid for pid, registered in patients if registered is not None and registered <= day]
        if not eligible[day]: raise ValueError(f'No eligible patients on {day}')
    completed, cancelled, no_show = TARGETS[year]
    total = completed + cancelled + no_show
    statuses = ['Completed']*completed + ['Cancelled']*cancelled + ['No-show']*no_show
    rng.shuffle(statuses)
    # Each doctor has 16 unique half-hour slots per day, 08:00–16:00.
    # Model appointment capacity first, then create corresponding schedule intervals.
    doctor_ids = sorted(doctors)
    available_keys = [(day, did, slot) for day in days for did in doctor_ids for slot in range(16)]
    if total > len(available_keys): raise ValueError('Insufficient modeled doctor capacity')
    # Weight weekdays by rejection sampling; do not allow duplicate doctor/day/time.
    selected = set()
    while len(selected) < total:
        day = rng.choice(days)
        if day.weekday() >= 5 and rng.random() > 0.55: continue
        did = rng.choice(doctor_ids)
        slot = rng.randrange(16)
        selected.add((day, did, slot))
    appointments = sorted(selected)
    writers = {}
    handles = []
    counts = Counter()
    try:
        for entity, fields in HEADERS.items():
            f = (out / f'{entity}_historical_{year}.csv').open('w', newline='', encoding='utf-8')
            handles.append(f)
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            writers[entity] = w
        schedule_days = set()
        t_index = b_index = tx_index = fb_index = 0
        for i, ((day, did, slot), status) in enumerate(zip(appointments, statuses), 1):
            patient_id = rng.choice(eligible[day])
            appt_id = f'H{str(year)[-2:]}-APT-{i:06d}'
            appointment_time = f'{8 + slot//2:02d}:{(slot%2)*30:02d}:00'
            writers['appointments'].writerow(dict(appointment_id=appt_id, patient_id=patient_id,
                doctor_id=did, appointment_date=day.isoformat(), appointment_time=appointment_time,
                reason_for_visit='Synthetic historical outpatient visit', status=status))
            counts['appointments'] += 1
            counts[f'appointments_{status}'] += 1
            schedule_days.add((day,did))
            if status != 'Completed': continue
            t_index += 1
            treatment_id = f'H{str(year)[-2:]}-TRT-{t_index:06d}'
            treatment_type, low, high = rng.choice(TREATMENTS)
            cost = f'{rng.uniform(low,high):.2f}'
            writers['treatments'].writerow(dict(treatment_id=treatment_id, appointment_id=appt_id,
                treatment_type=treatment_type, description=f'Synthetic {treatment_type.lower()}',
                cost=cost, treatment_date=day.isoformat()))
            counts['treatments'] += 1
            b_index += 1
            bill_id = f'H{str(year)[-2:]}-BIL-{b_index:06d}'
            # Every completed treatment is billed and given one final transaction.
            bill_status = rng.choices(['Paid','Failed'], weights=[93,7], k=1)[0]
            method = rng.choice(METHODS)
            writers['billing'].writerow(dict(bill_id=bill_id, patient_id=patient_id,
                treatment_id=treatment_id, bill_date=day.isoformat(), amount=cost,
                payment_method=method, payment_status=bill_status))
            counts['billing'] += 1
            tx_index += 1
            tx_status = 'Successful' if bill_status == 'Paid' else 'Failed'
            writers['payment_transactions'].writerow(dict(transaction_id=f'H{str(year)[-2:]}-TXN-{tx_index:06d}',
                bill_id=bill_id, transaction_at=stamp(day, 17, rng.randrange(60)),
                transaction_amount=cost, payment_method=method, transaction_status=tx_status,
                gateway_reference=f'HIST-{year}-{tx_index:06d}' if method != 'Cash' else '',
                failure_reason='Synthetic finalized failed payment' if tx_status == 'Failed' else '',
                source_type='Synthetic'))
            counts['payment_transactions'] += 1
            if rng.random() < 0.62:
                fb_index += 1
                rating = rng.choices([1,2,3,4,5], weights=[5,8,19,37,31], k=1)[0]
                writers['patient_feedback'].writerow(dict(feedback_id=f'H{str(year)[-2:]}-FDB-{fb_index:06d}',
                    appointment_id=appt_id, patient_id=patient_id, rating=rating,
                    feedback_category='Positive' if rating >= 4 else 'Neutral' if rating == 3 else 'Negative',
                    comments='Synthetic historical patient feedback', submitted_at=stamp(day, 18, rng.randrange(60)),
                    source_type='Synthetic'))
                counts['patient_feedback'] += 1
        for i,(day,did) in enumerate(sorted(schedule_days), 1):
            writers['doctor_schedules'].writerow(dict(schedule_id=f'H{str(year)[-2:]}-SCH-{i:06d}',
                doctor_id=did, department_id=mapping[did], schedule_date=day.isoformat(),
                start_time='08:00:00', end_time='16:00:00', slot_minutes=30,
                schedule_status='Available', source_type='Synthetic'))
            counts['doctor_schedules'] += 1
    finally:
        for f in handles: f.close()
    assert counts['appointments'] == total
    assert counts['appointments_Completed'] == completed
    assert counts['appointments_Cancelled'] == cancelled
    assert counts['appointments_No-show'] == no_show
    assert counts['billing'] == counts['treatments'] == counts['payment_transactions'] == completed
    (out / 'manifest.json').write_text(json.dumps({'year':year,'seed':360000+year,
        'synthetic':True,'appointment_status_closed':True,'billing_payment_pending':0,
        'counts':dict(counts)}, indent=2), encoding='utf-8')
    print(year, dict(counts))

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--patients', type=Path, required=True)
    parser.add_argument('--doctors', type=Path, required=True)
    parser.add_argument('--mappings', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=Path('data/historical'))
    parser.add_argument('--overwrite', action='store_true')
    args = parser.parse_args()
    patient_rows = read_csv(args.patients, ['patient_id','registration_date'])
    doctor_rows = read_csv(args.doctors, ['doctor_id'])
    map_rows = read_csv(args.mappings, ['doctor_id','department_id'])
    patients = []
    for row in patient_rows:
        pid = row['patient_id'].strip()
        raw = row['registration_date'].strip()
        if not pid or not raw: continue  # Null registration dates are not eligible for backfill.
        patients.append((pid, date.fromisoformat(raw)))
    if len(set(p for p,_ in patients)) != len(patients): raise ValueError('Duplicate patient IDs')
    doctors = {r['doctor_id'].strip() for r in doctor_rows}
    if not doctors or '' in doctors or len(doctors) != len(doctor_rows): raise ValueError('Invalid doctor IDs')
    mapping = {}
    for r in map_rows:
        did, dep = r['doctor_id'].strip(), r['department_id'].strip()
        if did in mapping or not dep: raise ValueError('Invalid or duplicate doctor-department mapping')
        mapping[did] = dep
    if set(mapping) != doctors: raise ValueError('Every doctor must have exactly one department mapping')
    if not patients: raise ValueError('No patients with registration dates')
    for year in (2024, 2025):
        out = args.output / str(year)
        if out.exists():
            if not args.overwrite: raise FileExistsError(f'{out} already exists; use --overwrite to replace generated CSVs')
            shutil.rmtree(out)
        out.mkdir(parents=True)
        generate(year, patients, doctors, mapping, out)
    print('CSV generation complete. No PostgreSQL changes made.')

if __name__ == '__main__': main()
