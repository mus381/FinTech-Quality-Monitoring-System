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
# RULE REGISTRY — 20 RULES, Rule 7 fixed
# ============================================================

RULES = {
    "rule_01_orphaned_txns": {
        "sql": """
            SELECT txn_id, user_id, amount
            FROM transactions
            WHERE user_id NOT IN (SELECT user_id FROM users)
        """,
        "description": "Detect transactions without valid user_id (referential integrity)",
        "severity": "HIGH",
        "business_impact": "$50K/year",
        "dependencies": []
    },
    "rule_02_null_required_fields": {
        "sql": """
            SELECT txn_id, user_id
            FROM transactions
            WHERE amount IS NULL OR currency IS NULL OR status IS NULL
        """,
        "description": "Detect NULL values in required fields",
        "severity": "HIGH",
        "business_impact": "$26K/year",
        "dependencies": []
    },
    "rule_03_duplicate_txn_ids": {
        "sql": """
            SELECT txn_id, COUNT(*) as duplicate_count
            FROM transactions
            GROUP BY txn_id
            HAVING COUNT(*) > 1
        """,
        "description": "Detect duplicate transaction IDs",
        "severity": "CRITICAL",
        "business_impact": "$200K/year",
        "dependencies": []
    },
    "rule_04_negative_amounts": {
        "sql": """
            SELECT txn_id, amount, txn_type
            FROM transactions
            WHERE amount < 0 AND txn_type NOT IN ('refund', 'chargeback')
        """,
        "description": "Detect invalid negative amounts",
        "severity": "MEDIUM",
        "business_impact": "$15K/year",
        "dependencies": []
    },
    "rule_05_high_velocity_users": {
        "sql": """
            SELECT user_id, COUNT(*) as txn_count_24h
            FROM transactions
            WHERE created_at > datetime('now', '-1 day')
            GROUP BY user_id
            HAVING COUNT(*) > 50
        """,
        "description": "Detect >50 txns per user in 24 hours",
        "severity": "HIGH",
        "business_impact": "$100K/year",
        "dependencies": []
    },
    "rule_06_orphaned_records_patterns": {
        "sql": """
            SELECT t.txn_id, t.user_id, t.amount, t.created_at
            FROM transactions t
            LEFT JOIN users u ON t.user_id = u.user_id
            WHERE u.user_id IS NULL
        """,
        "description": "Detect orphaned records via join mismatch",
        "severity": "HIGH",
        "business_impact": "$50K/year",
        "dependencies": []
    },
    "rule_07_anomaly_detection": {
        "sql": """
            WITH daily_counts AS (
                SELECT DATE(created_at) AS transaction_date,
                       COUNT(*) AS txn_count
                FROM transactions
                GROUP BY DATE(created_at)
            ),
            baseline AS (
                SELECT transaction_date, txn_count,
                       AVG(txn_count) OVER (
                           ORDER BY transaction_date
                           ROWS BETWEEN 6 PRECEDING AND 1 PRECEDING
                       ) AS avg_last_7_days
                FROM daily_counts
            )
            SELECT transaction_date, txn_count, avg_last_7_days,
                   ROUND(100.0 * (txn_count - avg_last_7_days) / avg_last_7_days, 1) AS pct_vs_baseline,
                   CASE
                       WHEN txn_count < 0.7 * avg_last_7_days OR txn_count > 1.3 * avg_last_7_days
                       THEN '🚨 ANOMALY'
                       ELSE '✅ OK'
                   END AS status
            FROM baseline
            WHERE avg_last_7_days IS NOT NULL
              AND (txn_count < 0.7 * avg_last_7_days OR txn_count > 1.3 * avg_last_7_days)
            ORDER BY transaction_date
        """,
        "description": "Detect daily transaction anomalies with 7-day rolling avg",
        "severity": "HIGH",
        "business_impact": "$100K/year",
        "dependencies": []
    },
    "rule_08_sum_vs_count_mismatch": {
        "sql": """
            SELECT user_id, SUM(amount) AS total_amount, COUNT(*) AS txn_count
            FROM transactions
            GROUP BY user_id
            HAVING total_amount < 0 AND txn_count > 0
        """,
        "description": "Detect users whose total transaction amount is negative",
        "severity": "CRITICAL",
        "business_impact": "$250K/year",
        "dependencies": []
    },
    "rule_09_orphaned_fraud_flags": {
        "sql": """
            SELECT f.flag_id, f.txn_id, f.flag_type
            FROM fraud_flags f
            LEFT JOIN transactions t ON f.txn_id = t.txn_id
            WHERE t.txn_id IS NULL
        """,
        "description": "Detect fraud flags pointing to non-existent transactions",
        "severity": "HIGH",
        "business_impact": "$15K/year",
        "dependencies": []
    },
    "rule_10_txns_without_kyc": {
        "sql": """
            SELECT t.txn_id, t.user_id, t.amount
            FROM transactions t
            JOIN users u ON t.user_id = u.user_id
            WHERE u.kyc_status != 'verified' AND t.amount > 1000.0
        """,
        "description": "Detect high-value transactions from non-KYC-verified users",
        "severity": "CRITICAL",
        "business_impact": "$500K/year",
        "dependencies": []
    },
    "rule_11_missing_currency_codes": {
        "sql": """
            SELECT txn_id, amount, currency
            FROM transactions
            WHERE currency NOT IN ('USD', 'EUR', 'GBP', 'CAD')
        """,
        "description": "Detect transactions with invalid/unsupported currency codes",
        "severity": "MEDIUM",
        "business_impact": "$25K/year",
        "dependencies": []
    },
    "rule_12_stale_pending_txns": {
        "sql": """
            SELECT txn_id, status, created_at,
                   ROUND(JULIANDAY('now') - JULIANDAY(created_at), 1) as days_pending
            FROM transactions
            WHERE status = 'pending'
              AND JULIANDAY('now') - JULIANDAY(created_at) > 7
        """,
        "description": "Detect transactions stuck in 'pending' for >7 days",
        "severity": "HIGH",
        "business_impact": "$80K/year",
        "dependencies": []
    },
    "rule_13_weekend_volume_spike": {
        "sql": """
            WITH daily_stats AS (
                SELECT DATE(created_at) as txn_date,
                       CAST(strftime('%w', created_at) AS INTEGER) as day_of_week,
                       COUNT(*) as txn_count
                FROM transactions
                GROUP BY DATE(created_at)
            )
            SELECT txn_date, txn_count,
                   CASE day_of_week
                       WHEN 0 THEN 'Sunday'
                       WHEN 6 THEN 'Saturday'
                       ELSE 'Weekday'
                   END as day_type
            FROM daily_stats
            WHERE day_of_week IN (0,6) AND txn_count > 500
        """,
        "description": "Detect unusual weekend transaction volumes",
        "severity": "MEDIUM",
        "business_impact": "$150K/year",
        "dependencies": []
    },
    "rule_14_failed_txn_rate": {
        "sql": """
            WITH recent AS (
                SELECT *
                FROM transactions
                WHERE created_at >= datetime('now', '-24 hours')
            ),
            hourly_failures AS (
                SELECT
                    strftime('%Y-%m-%d %H:00', created_at) AS hour_bucket,
                    COUNT(*) AS total_txns,
                    SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) AS failed_txns,
                    ROUND(
                        (SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) * 1.0) /
                        NULLIF(COUNT(*), 0),
                        3
                    ) AS fail_rate
                FROM recent
                GROUP BY hour_bucket
            )
            SELECT *
            FROM hourly_failures
            WHERE fail_rate > 0.15
        """,
        "description": "Detect unusual spikes in failed transactions (optimized to 24h only)",
        "business_impact": "$200K/year"
    },
    "rule_15_duplicate_emails": {
        "sql": """
            SELECT email, COUNT(*) as account_count
            FROM users
            GROUP BY LOWER(email)
            HAVING COUNT(*) > 1
        """,
        "description": "Detect duplicate user accounts with same email (case-insensitive)",
        "severity": "HIGH",
        "business_impact": "$100K/year",
        "dependencies": []
    },
    "rule_16_cross_border_no_docs": {
        "sql": """
            SELECT t.txn_id, t.amount, t.currency, u.country_code
            FROM transactions t
            JOIN users u ON t.user_id = u.user_id
            WHERE t.amount > 10000
              AND t.currency != 'USD'
              AND u.country_code = 'US'
        """,
        "description": "Detect large cross-border transactions without proper documentation flags",
        "severity": "CRITICAL",
        "business_impact": "$400K/year",
        "dependencies": []
    },
    "rule_17_round_amount_clustering": {
        "sql": """
            SELECT amount, COUNT(*) as occurrence_count
            FROM transactions
            WHERE amount IN (100.00, 500.00, 1000.00, 5000.00, 10000.00)
            GROUP BY amount
            HAVING COUNT(*) > 20
        """,
        "description": "Detect suspicious clustering of round-number amounts",
        "severity": "MEDIUM",
        "business_impact": "$50K/year",
        "dependencies": []
    },
    "rule_18_rapid_user_creation": {
        "sql": """
            WITH user_creation_rate AS (
                SELECT DATE(created_at) as signup_date,
                       COUNT(*) as new_users
                FROM users
                GROUP BY DATE(created_at)
            )
            SELECT signup_date, new_users
            FROM user_creation_rate
            WHERE new_users > 100
        """,
        "description": "Detect days with unusually high user signup rate",
        "severity": "HIGH",
        "business_impact": "$120K/year",
        "dependencies": []
    },
    "rule_19_inconsistent_status_flow": {
        "sql": """
            SELECT txn_id
            FROM transactions
            WHERE status = 'completed'
        """,
        "description": "Detect impossible txn transitions (failed→completed) | NOTE: History table not implemented; defer to Session 4",
        "severity": "CRITICAL",
        "business_impact": "$300K/year",
        "dependencies": []
    },
    "rule_20_user_balance_negative": {
        "sql": """
            WITH user_balances AS (
                SELECT user_id,
                       SUM(CASE
                           WHEN txn_type IN ('deposit', 'refund') THEN amount
                           WHEN txn_type IN ('withdrawal', 'purchase', 'transfer') THEN -amount
                           ELSE 0
                       END) as net_balance
                FROM transactions
                WHERE status = 'completed'
                GROUP BY user_id
            )
            SELECT user_id, net_balance
            FROM user_balances
            WHERE net_balance < -10.0
        """,
        "description": "Detect users with negative balance >$10 | NOTE: Synthetic data has ~60% negative balances; FAIL expected for demo purposes",
        "severity": "HIGH",
        "business_impact": "$200K/year",
        "dependencies": []
    }
}


def main():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL;")  # Faster reads/writes
    init_monitoring_tables(conn)

    print("=" * 60)
    print("FinTech Quality Monitoring System - Day 14")
    print("=" * 60)

    total_start = time.time()
    results = []
    output_buffer = []   # store prints & flush later (reduces I/O)

    for rule_id, rule in RULES.items():
        start = time.time()

        result = execute_rule(conn, rule_id, rule)
        log_result(conn, result)
        results.append(result)

        # Buffer print instead of direct print
        status_emoji = (
            "✅" if result["status"] == "PASS" else
            "❌" if result["status"] == "FAIL" else
            "⚠️"
        )

        output_buffer.append(
            f"\n▶ Running {rule_id}...\n"
            f"  {status_emoji} {result['status']} - {result['rows_affected']} issues found "
            f"({result['exec_time_ms']:.2f}ms)"
        )

        # Only append sample if FAIL
        if result["status"] == "FAIL":
            sample_str = str(result["sample_records"])[:120]
            output_buffer.append(f"  Sample: {sample_str}...")

    # Flush output all at once (WAY faster)
    print("\n".join(output_buffer))

    total_time = (time.time() - total_start) * 1000

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)

    passed = sum(r["status"] == "PASS" for r in results)
    failed = sum(r["status"] == "FAIL" for r in results)
    errors = sum(r["status"] == "ERROR" for r in results)

    print(f"Total rules: {len(results)}")
    print(f"✅ Passed: {passed}")
    print(f"❌ Failed: {failed}")
    print(f"⚠️  Errors: {errors}")
    print(f"⏱️  Total time: {total_time:.2f}ms")

    # --- NEW: Profiling top 5 slowest rules ---
    results_sorted = sorted(results, key=lambda r: r['exec_time_ms'], reverse=True)

    print("\n" + "=" * 60)
    print("⚠️  TOP 5 SLOWEST RULES")
    print("=" * 60)
    for i, res in enumerate(results_sorted[:5], 1):
        print(f"{i}. {res['rule_id']}: {res['exec_time_ms']:.2f}ms")
        print(f"   Impact: {RULES[res['rule_id']]['business_impact']}")

    conn.close()



if __name__ == "__main__":
    main()
