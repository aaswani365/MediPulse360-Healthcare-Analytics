"""MediPulse 360 | Generate one synthetic payment transaction per synthetic bill.

Input:  data/synthetic/billing_synthetic.csv
Output: data/synthetic/payment_transactions_synthetic.csv
Run from the MediPulse360 project root.
No database changes are made.
"""
from pathlib import Path
from datetime import timedelta
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'data' / 'synthetic' / 'billing_synthetic.csv'
TARGET = ROOT / 'data' / 'synthetic' / 'payment_transactions_synthetic.csv'
REQUIRED = {'bill_id', 'bill_date', 'amount', 'payment_method', 'payment_status'}
STATUS_MAP = {'Paid': 'Successful', 'Pending': 'Pending', 'Failed': 'Failed'}


def main():
    if not SOURCE.is_file():
        raise FileNotFoundError(f'Missing input CSV: {SOURCE}')
    bills = pd.read_csv(SOURCE, dtype={'bill_id': 'string'}, keep_default_na=False)
    missing = REQUIRED - set(bills.columns)
    if missing:
        raise ValueError(f'Missing required columns: {sorted(missing)}')
    if len(bills) != 34800:
        raise ValueError(f'Expected 34,800 bills, got {len(bills):,}')
    if bills.bill_id.isna().any() or (bills.bill_id.str.strip() == '').any() or bills.bill_id.duplicated().any():
        raise ValueError('Bill IDs must be present and unique')
    if not bills.payment_status.isin(STATUS_MAP).all():
        raise ValueError(f'Unexpected billing status: {sorted(set(bills.payment_status) - set(STATUS_MAP))}')
    if bills.payment_method.isna().any() or (bills.payment_method.astype(str).str.strip() == '').any():
        raise ValueError('Missing payment methods')
    amounts = pd.to_numeric(bills.amount, errors='raise')
    if amounts.isna().any() or (amounts <= 0).any() or ((amounts * 100).round(0) - amounts * 100).abs().gt(1e-6).any():
        raise ValueError('Amounts must be positive with at most 2 decimal places')
    dates = pd.to_datetime(bills.bill_date, errors='raise')
    if dates.isna().any():
        raise ValueError('Missing bill dates')

    # Fixed offsets yield deterministic, timezone-aware timestamps in UTC.
    rows = []
    for i, (bill, amount, bill_date) in enumerate(zip(bills.itertuples(index=False), amounts, dates), 1):
        status = STATUS_MAP[bill.payment_status]
        offset_days = (i * 7) % 5
        offset_minutes = (i * 13) % 480
        when = (bill_date + pd.Timedelta(days=offset_days, hours=9, minutes=offset_minutes)).tz_localize('UTC')
        rows.append({
            'transaction_id': f'STX{i:07d}',
            'bill_id': str(bill.bill_id),
            'transaction_at': when.isoformat(),
            'transaction_amount': f'{amount:.2f}',
            'payment_method': bill.payment_method,
            'transaction_status': status,
            'gateway_reference': f'SIM-GW-{i:07d}' if bill.payment_method != 'Cash' else '',
            'failure_reason': 'Simulated payment failure' if status == 'Failed' else '',
            'source_type': 'Synthetic',
        })
    transactions = pd.DataFrame(rows)
    assert transactions.transaction_id.is_unique
    assert transactions.bill_id.is_unique
    assert transactions.bill_id.isin(bills.bill_id).all()
    assert len(transactions) == len(bills)
    assert (transactions.transaction_status == bills.payment_status.map(STATUS_MAP)).all()
    assert (transactions.transaction_amount.astype(float).round(2).to_numpy() == amounts.round(2).to_numpy()).all()
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    transactions.to_csv(TARGET, index=False)
    print(f'Created {TARGET} — {len(transactions):,} transactions')
    print('Payment transaction statuses:')
    print(transactions.transaction_status.value_counts().to_string())
    print(f'Total transaction attempt value: {amounts.sum():,.2f}')
    successful = amounts[bills.payment_status == 'Paid'].sum()
    print(f'Successful collection value: {successful:,.2f}')
    print('Note: failed and pending transaction amounts are NOT collected revenue.')
    print('No PostgreSQL tables were modified.')


if __name__ == '__main__':
    main()
