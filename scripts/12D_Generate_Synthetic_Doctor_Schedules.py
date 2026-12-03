"""MediPulse 360 | Step 12F: synthetic doctor schedules (CSV only).

Run from project root:
    python scripts/12D_Generate_Synthetic_Doctor_Schedules.py

Produces one 08:00–16:00, 30-minute Available schedule per doctor/day
with at least one generated appointment. This is a modeled capacity baseline,
not verified actual clinician availability. No PostgreSQL changes.
"""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data' / 'synthetic'
DOCTORS_FILE = DATA / 'doctors_synthetic.csv'
APPOINTMENTS_FILE = DATA / 'appointments_synthetic.csv'
OUTPUT = DATA / 'doctor_schedules_synthetic.csv'

DEPARTMENT_IDS = {
    'Dermatology': 'DEP001',
    'Oncology': 'DEP002',
    'Pediatrics': 'DEP003',
    'Cardiology': 'DEP004',
    'Neurology': 'DEP005',
    'Orthopedics': 'DEP006',
    'General Medicine': 'DEP007',
    'ENT': 'DEP008',
    'Gastroenterology': 'DEP009',
    'Pulmonology': 'DEP010',
    'Nephrology': 'DEP011',
    'Endocrinology': 'DEP012',
}
START_TIME = time(8, 0)
END_TIME = time(16, 0)
SLOT_MINUTES = 30


def read_csv(path: Path, required: set[str]) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f'Missing {path}. Run the earlier generators first.')
    with path.open('r', newline='', encoding='utf-8-sig') as handle:
        reader = csv.DictReader(handle)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f'{path.name}: missing columns {sorted(missing)}')
        return list(reader)


def main() -> None:
    doctors = read_csv(DOCTORS_FILE, {'doctor_id', 'specialization'})
    appointments = read_csv(APPOINTMENTS_FILE, {
        'appointment_id', 'doctor_id', 'appointment_date', 'appointment_time'
    })
    doctor_to_department: dict[str, str] = {}
    for row in doctors:
        doctor_id = row['doctor_id'].strip()
        specialization = row['specialization'].strip()
        if not doctor_id or doctor_id in doctor_to_department:
            raise ValueError(f'Blank or duplicate doctor ID: {doctor_id!r}')
        if specialization not in DEPARTMENT_IDS:
            raise ValueError(f'Unknown specialization: {specialization!r}')
        doctor_to_department[doctor_id] = DEPARTMENT_IDS[specialization]

    days: set[tuple[str, date]] = set()
    booked_slots: set[tuple[str, date, time]] = set()
    daily_bookings: Counter[tuple[str, date]] = Counter()
    for row in appointments:
        doctor_id = row['doctor_id'].strip()
        if doctor_id not in doctor_to_department:
            raise ValueError(f'Appointment references unknown doctor: {doctor_id}')
        day = date.fromisoformat(row['appointment_date'])
        appointment_time = time.fromisoformat(row['appointment_time'])
        minutes_from_start = (
            appointment_time.hour * 60 + appointment_time.minute
            - (START_TIME.hour * 60 + START_TIME.minute)
        )
        if (appointment_time.second != 0 or appointment_time.microsecond != 0
                or minutes_from_start < 0 or minutes_from_start % SLOT_MINUTES != 0
                or minutes_from_start + SLOT_MINUTES >
                (END_TIME.hour * 60 + END_TIME.minute
                 - START_TIME.hour * 60 - START_TIME.minute)):
            raise ValueError(f'Appointment outside modeled slots: {row}')
        slot_key = (doctor_id, day, appointment_time)
        if slot_key in booked_slots:
            raise ValueError(f'Double-booked doctor slot: {slot_key}')
        booked_slots.add(slot_key)
        days.add((doctor_id, day))
        daily_bookings[(doctor_id, day)] += 1

    if max(daily_bookings.values(), default=0) > 16:
        raise ValueError('More than 16 appointments in an eight-hour schedule')

    DATA.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open('w', newline='', encoding='utf-8') as handle:
        fields = [
            'schedule_id', 'doctor_id', 'department_id', 'schedule_date',
            'start_time', 'end_time', 'slot_minutes', 'schedule_status', 'source_type'
        ]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for i, (doctor_id, day) in enumerate(sorted(days, key=lambda x: (x[1], x[0])), 1):
            writer.writerow({
                'schedule_id': f'SSCH{i:07d}',
                'doctor_id': doctor_id,
                'department_id': doctor_to_department[doctor_id],
                'schedule_date': day.isoformat(),
                'start_time': START_TIME.isoformat(),
                'end_time': END_TIME.isoformat(),
                'slot_minutes': SLOT_MINUTES,
                'schedule_status': 'Available',
                'source_type': 'Synthetic',
            })

    schedule_count = len(days)
    print(f'Created {OUTPUT} — {schedule_count:,} schedules')
    print(f'Covered appointments: {len(appointments):,} / {len(appointments):,}')
    print(f'Doctor-days: {schedule_count:,}')
    print(f'Available appointment slots (modeled): {schedule_count * 16:,}')
    print(f'Booked slots: {len(booked_slots):,}')
    print(f'Max appointments per doctor/day: {max(daily_bookings.values(), default=0)}')
    print('Schedule: 08:00–16:00, 30-minute slots, Available')
    print('Note: schedules are synthetic assumptions, not actual staffing records.')
    print('No PostgreSQL tables were modified.')


if __name__ == '__main__':
    main()
