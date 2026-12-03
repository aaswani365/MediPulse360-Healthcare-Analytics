"""MediPulse360 Step 40F: read-only financial validation runner."""
import json
import os
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
SQL_FILE = ROOT / "scripts" / "39_financial_kpi_reconciliation.sql"
REPORT_FILE = ROOT / "logs" / "step40F_financial_validation_results.json"


def main():
    load_dotenv(ROOT / ".env")
    report = {
        "step": "40F",
        "mode": "FINANCIAL_READ_ONLY",
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "database_writes_enabled": False,
        "checks": {},
        "status": "FAIL",
    }

    try:
        sql = SQL_FILE.read_text(encoding="utf-8")
        if not sql.lstrip().startswith("-- MediPulse360 V2 | Step 39"):
            raise RuntimeError("Unexpected SQL file header")

        statements = [
            part.strip() for part in sql.split(";") if part.strip()
        ]

        if len(statements) != 8:
            raise RuntimeError(
                f"Expected 8 SQL statements; found {len(statements)}"
            )

        sections = {}

        with psycopg.connect(
            host=os.getenv("DB_HOST", os.getenv("PGHOST", "localhost")),
            port=os.getenv("DB_PORT", os.getenv("PGPORT", "5432")),
            dbname=os.getenv("DB_NAME", os.getenv("PGDATABASE", "medipulse360_db")),
            user=os.getenv("DB_USER", os.getenv("PGUSER", "postgres")),
            password=os.getenv("DB_PASSWORD") or os.getenv("PGPASSWORD"),
            autocommit=True,
        ) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT current_database()")
                if cur.fetchone()[0] != "medipulse360_db":
                    raise RuntimeError("Unexpected database")

                for statement in statements:
                    cur.execute(statement)
                    if cur.description:
                        columns = [col.name for col in cur.description]
                        rows = [
                            dict(zip(columns, row))
                            for row in cur.fetchall()
                        ]
                        if rows:
                            section = rows[0].get("section")
                            if section:
                                sections[section] = rows

        expected_sections = {
            "01_BILL_DATE_SUMMARY",
            "02_BILL_DATE_BY_YEAR",
            "03_TRANSACTION_DATE_SUMMARY",
            "04_TRANSACTION_STATUS_BY_YEAR",
            "05_BILL_VS_TX_RECONCILIATION",
            "06_FINANCIAL_DATA_QUALITY",
        }

        if set(sections) != expected_sections:
            raise RuntimeError("Financial SQL sections missing or unexpected")

        reconciliation = sections["05_BILL_VS_TX_RECONCILIATION"][0]
        quality = sections["06_FINANCIAL_DATA_QUALITY"][0]

        collection_difference = Decimal(
            str(reconciliation["collection_difference"])
        )
        failed_difference = Decimal(
            str(reconciliation["failed_difference"])
        )

        reconciliation_pass = (
            reconciliation["result"] == "PASS"
            and abs(collection_difference) < Decimal("0.01")
            and abs(failed_difference) < Decimal("0.01")
        )

        quality_fields = [
            "duplicate_bill_ids",
            "invalid_billed_amount",
            "invalid_attempt_amount",
            "over_collected_bills",
            "no_transaction_history",
        ]

        quality_pass = all(
            quality[field] == 0 for field in quality_fields
        )

        report["checks"] = {
            "sql_sections": "PASS",
            "bill_vs_transaction": (
                "PASS" if reconciliation_pass else "FAIL"
            ),
            "financial_data_quality": (
                "PASS" if quality_pass else "FAIL"
            ),
        }

        report["financial_summary"] = {
            key: str(value)
            for key, value in
            sections["01_BILL_DATE_SUMMARY"][0].items()
        }

        report["reconciliation"] = {
            key: str(value)
            for key, value in reconciliation.items()
        }

        report["data_quality"] = {
            key: str(value)
            for key, value in quality.items()
        }

        if not reconciliation_pass or not quality_pass:
            raise RuntimeError("Financial reconciliation or quality check failed")

        report["status"] = "PASS"

    except Exception as exc:
        report["error"] = str(exc)

    finally:
        report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        REPORT_FILE.parent.mkdir(exist_ok=True)
        REPORT_FILE.write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )
        print("MediPulse360 | Step 40F | FINANCIAL_READ_ONLY")
        for name, result in report["checks"].items():
            print(f"[{result}] {name}")
        if "error" in report:
            print("[ERROR]", report["error"])
        print("Result:", report["status"])
        print("Report:", REPORT_FILE)

    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
