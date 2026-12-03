"""MediPulse 360 | Generate 49,800 synthetic appointments (CSV only).

Run from the project root:
    python scripts/12B_Generate_Synthetic_Appointments.py

Requires the previously generated patients_synthetic.csv and doctors_synthetic.csv.
No database connections or writes are made.
"""
from __future__ import annotations

import csv
import random
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

SEED = 3602027
TARGET = 49_800
START = date(2026, 1, 1)
END = date(2026, 10, 31)
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data' / 'synthetic'
OUTPUT = DATA / 'appointments_synthetic.csv'
rng = random.Random(SEED)


def read_ids(filename: str, id_field: str) -> list[str]:
    path = DATA / filename
    if not path.exists():
        raise FileNotFoundError(f'Missing {path}; run Step 12B patient/doctor generator first.')
    with path.open(newline='', encoding='utf-8-sig') as stream:
        reader = csv.DictReader(stream)
        if id_field not in (reader.fieldnames or []):
            raise ValueError(f'{path} is missing column {id_field}')
        ids = [row[id_field].strip() for row in reader]
    if not ids or len(ids) != len(set(ids)) or any(not v for v in ids):
        raise ValueError(f'{filename} has empty or duplicate IDs')
    return ids


def distribute_daily_counts() -> list[tuple[date, int]]:
    days = [START + timedelta(days=i) for i in range((END - START).days + 1)]
    # Higher outpatient volume on weekdays; lower on weekends.
    weights = [1.0 if day.weekday() < 5 else 0.55 for day in days]
    total_weight = sum(weights)
    quotas = [TARGET * weight / total_weight for weight in weights]
    counts = [int(q) for q in quotas]
    remainder = TARGET - sum(counts)
    order = sorted(range(len(days)), key=lambda i: (-(quotas[i] - counts[i]), i))
    for i in order[:remainder]:
        counts[i] += 1
    assert sum(counts) == TARGET
    return list(zip(days, counts))


def main() -> None:
    patients = read_ids('patients_synthetic.csv', 'patient_id')
    doctors = read_ids('doctors_synthetic.csv', 'doctor_id')
    # 16 non-overlapping half-hour slots per doctor, 08:00 through 15:30.
    slots = [f'{8 + k // 2:02d}:{(k % 2) * 30:02d}:00' for k in range(16)]
    capacity = len(doctors) * len(slots)
    DATA.mkdir(parents=True, exist_ok=True)
    status_counts: Counter[str] = Counter()
    used_pairs = set()
    record_no = 0
    with OUTPUT.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            'appointment_id', 'patient_id', 'doctor_id', 'appointment_date',
            'appointment_time', 'reason_for_visit', 'status',
        ])
        writer.writeheader()
        for day, daily_count in distribute_daily_counts():
            if daily_count > capacity:
                raise ValueError(f'Daily demand exceeds available doctor slots on {day}')
            # Sampling unique (doctor, time) combinations prevents double-booking.
            selected = rng.sample(range(capacity), daily_count)
            for slot_index in selected:
                doctor_index, time_index = divmod(slot_index, len(slots))
                doctor_id = doctors[doctor_index]
                time_str = slots[time_index]
                key = (doctor_id, day.isoformat(), time_str)
                if key in used_pairs:
                    raise AssertionError(f'Duplicate doctor/time booking: {key}')
                used_pairs.add(key)
                patient_id = rng.choice(patients)
                # All generated visits are in the past; no future 'Scheduled' records.
                status = rng.choices(['Completed', 'Cancelled', 'No-show'], weights=[70, 17, 13])[0]
                status_counts[status] += 1
                record_no += 1
                writer.writerow({
                    'appointment_id': f'SA{record_no:06d}',
                    'patient_id': patient_id,
                    'doctor_id': doctor_id,
                    'appointment_date': day.isoformat(),
                    'appointment_time': time_str,
                    'reason_for_visit': rng.choice([
                        'Routine consultation', 'Follow-up visit', 'Preventive screening',
                        'Symptom assessment', 'Specialist consultation',
                    ]),
                    'status': status,
                })
    assert record_no == TARGET
    print(f'Created {OUTPUT} — {record_no:,} appointments')
    print(f'Unique doctor/date/time combinations: {len(used_pairs):,}')
    print(f'Date range: {START} to {END}')
    for status, count in sorted(status_counts.items()):
        print(f'{status}: {count:,}')
    print('No PostgreSQL tables were modified.')


if __name__ == '__main__':
    main()
