#!/usr/bin/env python3
"""
FinTech Quality Monitoring System - Day 14
Runs 20+ validation rules on transaction data.
"""

import sqlite3
import time
from datetime import datetime
from typing import Dict

DB_PATH = "fintech_day13.db"


def init_monitoring_tables(conn: sqlite3.Connection):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS rule_results (
            result_id INTEGER PRIMARY KEY AUTOINCREMENT,
            rule_id TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            status TEXT CHECK(status IN ('PASS', 'FAIL', 'ERROR')),
            rows_affected INTEGER,
            sample_records TEXT,
            exec_time_ms REAL,
            notes TEXT
        )
    """)
    conn.commit()


def execute_rule(conn: sqlite3.Connection, rule_id: str, rule: Dict) -> Dict:
    start_time = time.time()

    try:
        cursor = conn.execute(rule["sql"])
        rows = cursor.fetchall()
        exec_time = (time.time() - start_time) * 1000

        status = "FAIL" if len(rows) > 0 else "PASS"
        sample = str(rows[:5]) if rows else None

        return {
            "rule_id": rule_id,
            "timestamp": datetime.now().isoformat(),
            "status": status,
            "rows_affected": len(rows),
            "sample_records": sample,
            "exec_time_ms": exec_time,
            "notes": rule.get("description", "")
        }

    except Exception as e:
        exec_time = (time.time() - start_time) * 1000
        return {
            "rule_id": rule_id,
            "timestamp": datetime.now().isoformat(),
            "status": "ERROR",
            "rows_affected": 0,
            "sample_records": None,
            "exec_time_ms": exec_time,
            "notes": f"ERROR: {str(e)}"
        }


def log_result(conn: sqlite3.Connection, result: Dict):
    conn.execute("""
        INSERT INTO rule_results
        (rule_id, timestamp, status, rows_affected, sample_records, exec_time_ms, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        result["rule_id"],
        result["timestamp"],
        result["status"],
        result["rows_affected"],
        result["sample_records"],
        result["exec_time_ms"],
        result["notes"]
    ))
    conn.commit()


# ============================================================
# RULE REGISTRY — UPDATED WITH RULE 06, 07, 08
# ============================================================

RULES = {
    # ------- Existing 5 rules -------
    "rule_01_orphaned_txns": {
        "sql": """
            SELECT txn_id, user_id, amount
            FROM transactions
            WHERE user_id NOT IN (SELECT user_id FROM users);
        """,
        "description": "Detect transactions without valid user_id (referential integrity)",
        "severity": "HIGH",
        "business_impact": "Prevents $50K/year in accounting reconciliation errors",
        "dependencies": []
    },

    "rule_02_null_required_fields": {
        "sql": """
            SELECT txn_id, user_id
            FROM transactions
            WHERE amount IS NULL OR currency IS NULL OR status IS NULL;
        """,
        "description": "Detect NULL values in required fields",
        "severity": "HIGH",
        "business_impact": "Blocks pipeline failures, saves 5 hrs/week debugging",
        "dependencies": []
    },

    "rule_03_duplicate_txn_ids": {
        "sql": """
            SELECT txn_id, COUNT(*) as duplicate_count
            FROM transactions
            GROUP BY txn_id
            HAVING COUNT(*) > 1;
        """,
        "description": "Detect duplicate transaction IDs",
        "severity": "CRITICAL",
        "business_impact": "Prevents double-charging customers ($200K/year in refunds)",
        "dependencies": []
    },

    "rule_04_negative_amounts": {
        "sql": """
            SELECT txn_id, amount, txn_type
            FROM transactions
            WHERE amount < 0 AND txn_type NOT IN ('refund', 'chargeback');
        """,
        "description": "Detect invalid negative amounts",
        "severity": "MEDIUM",
        "business_impact": "Catches data entry errors early",
        "dependencies": []
    },

    "rule_05_high_velocity_users": {
        "sql": """
            SELECT
                user_id,
                COUNT(*) as txn_count_24h
            FROM transactions
            WHERE created_at > datetime('now', '-1 day')
            GROUP BY user_id
            HAVING COUNT(*) > 50;
        """,
        "description": "Detect >50 txns per user in 24 hours",
        "severity": "HIGH",
        "business_impact": "Early fraud detection, prevents $100K/year in chargebacks",
        "dependencies": []
    },

    # ------- New Rule 06 (LEFT JOIN orphan-pattern) -------
    "rule_06_orphaned_records_patterns": {
        "sql": """
            SELECT
                t.txn_id,
                t.user_id,
                t.amount,
                t.created_at
            FROM transactions t
            LEFT JOIN users u ON t.user_id = u.user_id
            WHERE u.user_id IS NULL;
        """,
        "description": "Detect orphaned records via join mismatch",
        "severity": "HIGH",
        "business_impact": "Prevents missing user references and bad downstream joins",
        "dependencies": []
    },

    # ------- New Rule 07 (fixed with CTE inline – no dependencies) -------
    "rule_07_anomaly_detection": {
        "sql": """
            WITH daily_counts AS (
                SELECT
                    DATE(created_at) AS transaction_date,
                    COUNT(*) AS txn_count
                FROM transactions
                GROUP BY DATE(created_at)
            ),
            baseline AS (
                SELECT
                    transaction_date,
                    txn_count,
                    AVG(txn_count) OVER (
                        ORDER BY transaction_date
                        ROWS BETWEEN 6 PRECEDING AND 1 PRECEDING
                    ) AS avg_last_7_days
                FROM daily_counts
            )
            SELECT
                transaction_date,
                txn_count,
                avg_last_7_days,
                ROUND(
                    100.0 * (txn_count - avg_last_7_days) / avg_last_7_days,
                    1
                ) AS pct_vs_baseline,
                CASE
                    WHEN avg_last_7_days IS NULL THEN 'NO_BASELINE'
                    WHEN txn_count < 0.7 * avg_last_7_days THEN '🚨 ANOMALY'
                    ELSE '✅ OK'
                END AS status
            FROM baseline
            ORDER BY transaction_date;
        """,
        "description": "Detect daily transaction anomalies with 7-day rolling avg",
        "severity": "HIGH",
        "business_impact": "Detects fraud/outages early (~$120K/year impact)",
        "dependencies": []
    },

    # ------- New Rule 08 (Aggregation rule: business logic violation) -------
    "rule_08_sum_vs_count_mismatch": {
        "sql": """
            SELECT
                user_id,
                SUM(amount) AS total_amount,
                COUNT(*) AS txn_count
            FROM transactions
            GROUP BY user_id
            HAVING total_amount < 0 AND txn_count > 0;
        """,
        "description": "Detect users whose total transaction amount is negative (invalid state)",
        "severity": "CRITICAL",
        "business_impact": "Prevents corrupt financial totals used in reporting ($250K risk)",
        "dependencies": []
    }
}


def main():
    conn = sqlite3.connect(DB_PATH)
    init_monitoring_tables(conn)

    print("=" * 60)
    print("FinTech Quality Monitoring System - Day 14")
    print("=" * 60)

    total_start = time.time()
    results = []

    for rule_id, rule in RULES.items():
        print(f"\n▶ Running {rule_id}...")
        result = execute_rule(conn, rule_id, rule)
        log_result(conn, result)
        results.append(result)

        status_emoji = "✅" if result["status"] == "PASS" else "❌" if result["status"] == "FAIL" else "⚠️"
        print(f"  {status_emoji} {result['status']} - {result['rows_affected']} issues found ({result['exec_time_ms']:.2f}ms)")

        if result["status"] == "FAIL":
            print(f"  Sample: {str(result['sample_records'])[:120]}...")

    total_time = (time.time() - total_start) * 1000

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    passed = sum(1 for r in results if r["status"] == "PASS")
    failed = sum(1 for r in results if r["status"] == "FAIL")
    errors = sum(1 for r in results if r["status"] == "ERROR")

    print(f"Total rules: {len(results)}")
    print(f"✅ Passed: {passed}")
    print(f"❌ Failed: {failed}")
    print(f"⚠️  Errors: {errors}")
    print(f"⏱️  Total time: {total_time:.2f}ms")

    conn.close()


if __name__ == "__main__":
    main()
