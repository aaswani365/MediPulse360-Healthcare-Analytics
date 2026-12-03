"""MediPulse 360 — deterministic synthetic patient and doctor CSV generator.

Generates 14,950 patients and 140 doctors; does not connect to or modify PostgreSQL.
Requires: faker (pip install faker)
"""
from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path
from faker import Faker

SEED = 3602026
rng = random.Random(SEED)
fake = Faker('en_IN')
Faker.seed(SEED)
ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / 'data' / 'synthetic'
OUTPUT.mkdir(parents=True, exist_ok=True)

DEPARTMENTS = [
    'Dermatology', 'Oncology', 'Pediatrics', 'Cardiology', 'Neurology',
    'Orthopedics', 'General Medicine', 'ENT', 'Gastroenterology',
    'Pulmonology', 'Nephrology', 'Endocrinology',
]
BRANCHES = ['Central Hospital', 'Eastside Clinic', 'Westside Clinic']
INSURERS = ['MediPulse Demo Insurance A', 'MediPulse Demo Insurance B', 'Self-pay']


def random_date(start: date, end: date) -> date:
    return start + timedelta(days=rng.randint(0, (end - start).days))


def generate_patients() -> None:
    path = OUTPUT / 'patients_synthetic.csv'
    fields = [
        'patient_id', 'first_name', 'last_name', 'gender', 'date_of_birth',
        'contact_number', 'address', 'registration_date', 'insurance_provider',
        'insurance_number', 'email',
    ]
    with path.open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for n in range(1, 14951):
            gender = rng.choice(['Female', 'Male'])
            first = fake.first_name_female() if gender == 'Female' else fake.first_name_male()
            last = fake.last_name()
            insurer = rng.choice(INSURERS)
            writer.writerow({
                'patient_id': f'SP{n:06d}',
                'first_name': first[:100],
                'last_name': last[:100],
                'gender': gender,
                'date_of_birth': random_date(date(1940, 1, 1), date(2023, 12, 31)).isoformat(),
                'contact_number': f'DEMO-P{n:06d}',
                'address': f'Synthetic Address {n}, Demo City',
                'registration_date': random_date(date(2024, 1, 1), date(2025, 12, 31)).isoformat(),
                'insurance_provider': insurer,
                'insurance_number': '' if insurer == 'Self-pay' else f'DEMO-INS-{n:06d}',
                'email': f'patient{n:06d}@example.com',
            })
    print(f'Created {path} — 14,950 records')


def generate_doctors() -> None:
    path = OUTPUT / 'doctors_synthetic.csv'
    fields = [
        'doctor_id', 'first_name', 'last_name', 'specialization',
        'phone_number', 'years_experience', 'hospital_branch', 'email',
    ]
    with path.open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for n in range(1, 141):
            writer.writerow({
                'doctor_id': f'SD{n:06d}',
                'first_name': fake.first_name()[:100],
                'last_name': fake.last_name()[:100],
                'specialization': DEPARTMENTS[(n - 1) % len(DEPARTMENTS)],
                'phone_number': f'DEMO-D{n:06d}',
                'years_experience': rng.randint(3, 32),
                'hospital_branch': BRANCHES[(n - 1) % len(BRANCHES)],
                'email': f'doctor{n:06d}@example.com',
            })
    print(f'Created {path} — 140 records')


if __name__ == '__main__':
    generate_patients()
    generate_doctors()
    print('Generation complete. No database tables were modified.')
