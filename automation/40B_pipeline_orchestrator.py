"""MediPulse360 Step 40B: safe read-only orchestration foundation.

Default: plan-only. --run-readonly executes only the 40A preflight.
No ingestion scripts, SQL migrations, or historical backfills are executed.
"""
from __future__ import annotations
import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREFLIGHT = ROOT / 'automation' / '40A_automation_preflight.py'
LOG_DIR = ROOT / 'logs'


def run_incremental_dry_run() -> int:
    """Run preflight and incremental insert previews; never pass --apply."""
    entities = [
        'patients', 'doctors', 'doctor_departments',
        'doctor_schedules', 'appointments', 'treatments',
        'billing', 'payment_transactions', 'patient_feedback'
    ]
    loader = ROOT / 'automation' / '40D_incremental_master_loader.py'
    report_path = LOG_DIR / 'step40B_dry_run_results.json'
    LOG_DIR.mkdir(exist_ok=True)
    report = {
        'step': '40B',
        'mode': 'INCREMENTAL_DRY_RUN',
        'started_at_utc': datetime.now(timezone.utc).isoformat(),
        'database_writes_enabled': False,
        'stages': [],
        'status': 'FAIL'
    }

    def record(name, status, detail=''):
        report['stages'].append({
            'name': name, 'status': status, 'detail': detail
        })
        print(f'[{status}] {name}: {detail}', flush=True)

    try:
        if not PREFLIGHT.is_file() or not loader.is_file():
            raise RuntimeError('Required automation script missing')

        print('MediPulse360 | Step 40B | INCREMENTAL_DRY_RUN', flush=True)

        result = subprocess.run(
            [sys.executable, str(PREFLIGHT)],
            cwd=ROOT, check=False
        )
        preflight_report = LOG_DIR / 'step40A_preflight_results.json'
        if result.returncode != 0 or not preflight_report.is_file():
            raise RuntimeError('Preflight execution failed')

        preflight_data = json.loads(
            preflight_report.read_text(encoding='utf-8')
        )
        if preflight_data.get('failed', 1) != 0:
            raise RuntimeError('Preflight validation failed')
        record('preflight', 'PASS', 'Read-only checks passed')

        for entity in entities:
            csv_path = ROOT / 'data' / 'incoming' / f'new_{entity}.csv'
            if not csv_path.is_file():
                raise RuntimeError(f'Missing CSV: {csv_path}')
            record(f'file_{entity}', 'PASS', 'CSV exists')

        for entity in entities:
            csv_path = ROOT / 'data' / 'incoming' / f'new_{entity}.csv'
            result = subprocess.run(
                [
                    sys.executable, str(loader),
                    '--entity', entity,
                    '--operation', 'insert',
                    '--csv', str(csv_path)
                ],
                cwd=ROOT, check=False
            )
            if result.returncode != 0:
                raise RuntimeError(
                    f'Incremental preview failed for {entity}: '
                    f'exit code {result.returncode}'
                )
            record(f'dry_run_{entity}', 'PASS', 'Loader exit code 0')

        financial_runner = ROOT / 'automation' / '40F_financial_validation_runner.py'
        if not financial_runner.is_file():
            raise RuntimeError('Financial validation runner missing')

        result = subprocess.run(
            [sys.executable, str(financial_runner)],
            cwd=ROOT,
            check=False
        )

        financial_report = LOG_DIR / 'step40F_financial_validation_results.json'

        if result.returncode != 0 or not financial_report.is_file():
            raise RuntimeError('Financial validation execution failed')

        financial_data = json.loads(
            financial_report.read_text(encoding='utf-8')
        )

        required_checks = (
            'sql_sections',
            'bill_vs_transaction',
            'financial_data_quality'
        )

        if (
            financial_data.get('status') != 'PASS'
            or financial_data.get('database_writes_enabled') is not False
            or any(
                financial_data.get('checks', {}).get(name) != 'PASS'
                for name in required_checks
            )
        ):
            raise RuntimeError('Financial validation report failed')

        record(
            'financial_reconciliation',
            'PASS',
            'All three financial validation checks passed'
        )

        report['status'] = 'PASS'
        print('[PASS] Incremental previews and financial validation completed.', flush=True)

    except (OSError, ValueError, RuntimeError) as exc:
        record('pipeline_failure', 'FAIL', str(exc))

    finally:
        report['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
        report_path.write_text(
            json.dumps(report, indent=2), encoding='utf-8'
        )
        print('Result:', report['status'])
        print('Report:', report_path)
        print('No --apply flag was passed to the incremental loader.')

    return 0 if report['status'] == 'PASS' else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-readonly', action='store_true', help='Execute only the existing read-only preflight')
    parser.add_argument('--run-dry-run', action='store_true', help='Run preflight and nine incremental insert previews without --apply')
    args = parser.parse_args()
    if args.run_readonly and args.run_dry_run:
        parser.error('Choose only one execution mode')
    if args.run_dry_run:
        return run_incremental_dry_run()
    LOG_DIR.mkdir(exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()
    report = {'step': '40B', 'started_at_utc': now,
              'mode': 'READ_ONLY_PREFLIGHT' if args.run_readonly else 'PLAN_ONLY',
              'database_writes_enabled': False,
              'pipeline_stages': [
                  {'name': 'preflight', 'file': 'automation/40A_automation_preflight.py', 'allowed': True},
                  {'name': 'synthetic_import', 'file': 'scripts/15_Load_Synthetic_Data_To_PostgreSQL.py', 'allowed': False, 'reason': 'Idempotency not yet verified'},
                  {'name': 'historical_backfill', 'file': 'scripts/35_load_historical_data.py', 'allowed': False, 'reason': 'Historical batch already imported'},
                  {'name': 'financial_reconciliation', 'file': 'scripts/39_financial_kpi_reconciliation.sql', 'allowed': False, 'reason': 'SQL orchestration pending review'},
              ]}
    print('MediPulse360 | Step 40B | ' + report['mode'])
    for stage in report['pipeline_stages']:
        print(('READY' if stage['allowed'] else 'BLOCKED') + ' | ' + stage['name'])
    exit_code = 0
    if args.run_readonly:
        if not PREFLIGHT.is_file():
            print('ERROR: Missing automation/40A_automation_preflight.py')
            exit_code = 2
        else:
            completed = subprocess.run([sys.executable, str(PREFLIGHT)], cwd=ROOT, check=False)
            exit_code = completed.returncode
            preflight_report = LOG_DIR / 'step40A_preflight_results.json'
            if preflight_report.is_file():
                try:
                    data = json.loads(preflight_report.read_text(encoding='utf-8'))
                    if data.get('failed', 1) != 0:
                        exit_code = 1
                except (OSError, ValueError):
                    exit_code = 1
            else:
                exit_code = 1
    report['status'] = 'PASS' if exit_code == 0 else 'FAIL'
    report['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
    path = LOG_DIR / 'step40B_orchestration_results.json'
    path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print('Result:', report['status'])
    print('Report:', path)
    print('No database records were modified by this orchestrator.')
    return exit_code

if __name__ == '__main__':
    sys.exit(main())
