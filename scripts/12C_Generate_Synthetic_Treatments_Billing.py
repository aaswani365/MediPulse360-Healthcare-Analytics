"""MediPulse 360: generate synthetic treatment and billing CSVs (no DB writes).

Inputs: data/synthetic/appointments_synthetic.csv
Outputs: data/synthetic/treatments_synthetic.csv and billing_synthetic.csv
Run from project root: python scripts/12C_Generate_Synthetic_Treatments_Billing.py
"""
from pathlib import Path
import random
import pandas as pd

SEED = 36012
TARGET = 34_800
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data' / 'synthetic'

TREATMENTS = [
    ('Outpatient Consultation', 450, 1500),
    ('Diagnostic Assessment', 700, 3200),
    ('Laboratory Screening', 350, 2500),
    ('Minor Procedure', 1500, 8500),
    ('Follow-up Consultation', 300, 1000),
    ('Specialist Evaluation', 900, 4500),
    ('Imaging and Diagnostics', 1200, 7000),
    ('Therapeutic Session', 800, 4000),
]
METHODS = ['UPI', 'Credit Card', 'Debit Card', 'Cash', 'Insurance', 'Bank Transfer']


def main():
    path = DATA / 'appointments_synthetic.csv'
    if not path.exists():
        raise SystemExit(f'Missing input: {path}')
    appts = pd.read_csv(path, dtype=str, keep_default_na=False)
    required = {'appointment_id', 'patient_id', 'appointment_date', 'status'}
    if missing := required - set(appts.columns):
        raise SystemExit(f'Missing columns: {sorted(missing)}')
    if appts['appointment_id'].duplicated().any():
        raise SystemExit('Duplicate appointment IDs in input')
    completed = appts.loc[appts['status'].str.strip().str.casefold() == 'completed'].copy()
    if len(completed) < TARGET:
        raise SystemExit(f'Only {len(completed)} completed appointments; need {TARGET}')
    dates = pd.to_datetime(completed['appointment_date'], errors='coerce')
    if dates.isna().any():
        raise SystemExit('Invalid dates in completed appointments')
    if (completed['patient_id'].str.strip() == '').any():
        raise SystemExit('Missing patient IDs in completed appointments')
    # Stable sampling independent of input file ordering.
    completed = completed.sort_values('appointment_id').reset_index(drop=True)
    rng = random.Random(SEED)
    selected = sorted(rng.sample(range(len(completed)), TARGET))
    chosen = completed.iloc[selected].reset_index(drop=True)
    treatments, bills = [], []
    for i, a in enumerate(chosen.itertuples(index=False), start=1):
        tid = f'ST{i:06d}'
        bid = f'SB{i:06d}'
        treatment_type, minimum, maximum = rng.choice(TREATMENTS)
        cost = round(rng.uniform(minimum, maximum), 2)
        treatment_date = pd.Timestamp(a.appointment_date).date()
        # Bills may be issued on the visit day or within 3 days after.
        bill_date = treatment_date + pd.Timedelta(days=rng.randint(0, 3))
        payment_status = rng.choices(['Paid', 'Pending', 'Failed'], weights=[72, 20, 8], k=1)[0]
        method = rng.choice(METHODS)
        treatments.append({
            'treatment_id': tid,
            'appointment_id': a.appointment_id,
            'treatment_type': treatment_type,
            'description': f'Simulated {treatment_type.lower()} service',
            'cost': f'{cost:.2f}',
            'treatment_date': treatment_date.isoformat(),
        })
        bills.append({
            'bill_id': bid,
            'patient_id': a.patient_id,
            'treatment_id': tid,
            'bill_date': bill_date.isoformat(),
            'amount': f'{cost:.2f}',
            'payment_method': method,
            'payment_status': payment_status,
        })
    t = pd.DataFrame(treatments)
    b = pd.DataFrame(bills)
    assert len(t) == len(b) == TARGET
    assert t.treatment_id.is_unique and b.bill_id.is_unique
    assert t.appointment_id.is_unique
    assert b.treatment_id.isin(t.treatment_id).all()
    assert (pd.to_datetime(b.bill_date) >= pd.to_datetime(t.treatment_date)).all()
    DATA.mkdir(parents=True, exist_ok=True)
    t.to_csv(DATA / 'treatments_synthetic.csv', index=False)
    b.to_csv(DATA / 'billing_synthetic.csv', index=False)
    print(f'Created {DATA / "treatments_synthetic.csv"} — {len(t):,} records')
    print(f'Created {DATA / "billing_synthetic.csv"} — {len(b):,} records')
    print(f'Completed appointments without a generated treatment: {len(completed) - TARGET:,}')
    print('Payment status counts:')
    print(b.payment_status.value_counts().to_string())
    print('No PostgreSQL tables were modified.')


if __name__ == '__main__':
    main()
