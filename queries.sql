-- Query 1: Full table scan with function wrapper (ANTI-PATTERN)
-- Business case: Find all verified users from last 30 days
SELECT user_id, email
FROM users
WHERE UPPER(kyc_status) = 'VERIFIED'
  AND date(created_at) > date('now', '-30 days');

-- Query 2: Missing index on JOIN (ANTI-PATTERN)
-- Business case: Fraud analyst wants high-risk transactions with user details
SELECT t.txn_id, u.email, f.risk_score
FROM transactions t
JOIN users u ON t.user_id = u.user_id
JOIN fraud_flags f ON t.txn_id = f.txn_id
WHERE f.risk_score > 80;

-- Query 3: Correlated subquery (ANTI-PATTERN)
-- Business case: Find users with above-average transaction amounts
SELECT user_id, email
FROM users u
WHERE (
    SELECT AVG(amount)
    FROM transactions t
    WHERE t.user_id = u.user_id
) > 50.0;

-- Query 4: Unfiltered window function (SUBOPTIMAL)
-- Business case: Rank users by transaction volume for loyalty program
SELECT
    user_id,
    COUNT(*) as txn_count,
    RANK() OVER (ORDER BY COUNT(*) DESC) as loyalty_rank
FROM transactions
GROUP BY user_id;
