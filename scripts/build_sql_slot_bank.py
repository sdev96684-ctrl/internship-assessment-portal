"""Build and validate data/seed_sql_slot.json (14 shared intermediate/advanced SQLite problems)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from app.services.sql_engine import execute_readonly_sqlite


def _build_problems() -> list[dict]:
    return [
        {
            "title": "Top 2 Customers Per Region With Ties",
            "concept_tag": "sql_top_n_ties",
            "concept_tags": ["sql_window", "dense_rank", "aggregation"],
            "difficulty_level": 4,
            "estimated_minutes": 12,
            "order_sensitive": False,
            "statement": "SQLite dialect (window functions and CTEs available). Return each region's top 2 customers by total completed order spend, including all ties for rank 2. Output columns: region, customer_id, total_spend.",
            "reference_solution": (
                "WITH totals AS ("
                "  SELECT c.region, c.customer_id, SUM(o.amount) AS total_spend "
                "  FROM customers c JOIN orders o ON o.customer_id = c.customer_id "
                "  WHERE o.status = 'completed' "
                "  GROUP BY c.region, c.customer_id"
                "), ranked AS ("
                "  SELECT region, customer_id, total_spend, "
                "         DENSE_RANK() OVER (PARTITION BY region ORDER BY total_spend DESC) AS rnk "
                "  FROM totals"
                ") SELECT region, customer_id, total_spend FROM ranked WHERE rnk <= 2;"
            ),
            "approach_notes": "Filter completed orders before summing, then use DENSE_RANK() per region so ties at rank 2 are preserved.",
            "schema_sql": (
                "CREATE TABLE customers (customer_id INT PRIMARY KEY, region TEXT, name TEXT);"
                "CREATE TABLE orders (order_id INT PRIMARY KEY, customer_id INT, status TEXT, amount REAL);"
                "CREATE TABLE regions (region TEXT PRIMARY KEY, currency TEXT);"
            ),
            "sample_data": (
                "INSERT INTO regions VALUES ('North','USD'),('South','USD');"
                "INSERT INTO customers VALUES (1,'North','A'),(2,'North','B'),(3,'North','C'),(4,'South','D'),(5,'South','E');"
                "INSERT INTO orders VALUES (1,1,'completed',200),(2,2,'completed',150),(3,3,'completed',150),(4,4,'completed',300),(5,5,'cancelled',500);"
            ),
            "hidden_a_data": (
                "INSERT INTO regions VALUES ('East','USD'),('West','USD');"
                "INSERT INTO customers VALUES (1,'East','X'),(2,'East','Y'),(3,'East','Z'),(4,'West','W');"
                "INSERT INTO orders VALUES (1,1,'completed',100),(2,2,'completed',100),(3,3,'completed',100),(4,4,'cancelled',999);"
            ),
        },
        {
            "title": "Running Balance Per Bank Account",
            "concept_tag": "sql_running_total",
            "concept_tags": ["sql_window", "running_sum"],
            "difficulty_level": 4,
            "estimated_minutes": 10,
            "order_sensitive": True,
            "statement": "SQLite dialect. Compute the running balance for every posted transaction per account ordered by txn_date, txn_id. Credits add to balance; debits subtract. Output: account_id, txn_id, running_balance.",
            "reference_solution": (
                "SELECT account_id, txn_id, "
                "ROUND(SUM(CASE WHEN txn_type = 'credit' THEN amount ELSE -amount END) "
                "OVER (PARTITION BY account_id ORDER BY txn_date, txn_id ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 2) AS running_balance "
                "FROM transactions WHERE status = 'posted' ORDER BY account_id, txn_date, txn_id;"
            ),
            "approach_notes": "Use explicit ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW with txn_id tie-breaker.",
            "schema_sql": (
                "CREATE TABLE accounts (account_id INT PRIMARY KEY, holder TEXT);"
                "CREATE TABLE transactions (txn_id INT PRIMARY KEY, account_id INT, txn_date TEXT, txn_type TEXT, status TEXT, amount REAL);"
                "CREATE TABLE branches (branch_id INT PRIMARY KEY, city TEXT);"
            ),
            "sample_data": (
                "INSERT INTO accounts VALUES (1,'Mia'),(2,'Leo');"
                "INSERT INTO transactions VALUES (10,1,'2025-01-01','credit','posted',100),(11,1,'2025-01-02','debit','posted',40),(12,1,'2025-01-02','credit','pending',999),(13,2,'2025-01-01','credit','posted',50);"
            ),
            "hidden_a_data": (
                "INSERT INTO accounts VALUES (1,'A'),(2,'B');"
                "INSERT INTO transactions VALUES (1,1,'2025-02-01','credit','posted',10),(2,1,'2025-02-01','debit','posted',10),(3,1,'2025-02-01','debit','posted',5),(4,2,'2025-02-01','credit','void',20);"
            ),
        },
        {
            "title": "Month-Over-Month Revenue Change",
            "concept_tag": "sql_lag_lead",
            "concept_tags": ["sql_window", "lag", "time_series"],
            "difficulty_level": 4,
            "estimated_minutes": 10,
            "order_sensitive": True,
            "statement": "SQLite dialect. For each plan, show monthly paid revenue and the difference from the previous month (NULL if no prior month). Output: plan_name, month_key, revenue, mom_diff.",
            "reference_solution": (
                "WITH m AS ("
                "  SELECT p.plan_name, SUBSTR(i.paid_at,1,7) AS month_key, SUM(i.amount) AS revenue "
                "  FROM invoices i JOIN plans p ON p.plan_id = i.plan_id "
                "  WHERE i.paid_at IS NOT NULL GROUP BY p.plan_name, month_key"
                ") SELECT plan_name, month_key, revenue, "
                "revenue - LAG(revenue) OVER (PARTITION BY plan_name ORDER BY month_key) AS mom_diff "
                "FROM m ORDER BY plan_name, month_key;"
            ),
            "approach_notes": "Aggregate by month first, then apply LAG(revenue) partitioned by plan_name.",
            "schema_sql": (
                "CREATE TABLE plans (plan_id INT PRIMARY KEY, plan_name TEXT);"
                "CREATE TABLE subscriptions (sub_id INT PRIMARY KEY, plan_id INT);"
                "CREATE TABLE invoices (inv_id INT PRIMARY KEY, plan_id INT, paid_at TEXT, amount REAL);"
            ),
            "sample_data": (
                "INSERT INTO plans VALUES (1,'Pro'),(2,'Basic');"
                "INSERT INTO invoices VALUES (1,1,'2025-01-10',100),(2,1,'2025-02-10',160),(3,2,'2025-01-12',50),(4,2,NULL,500);"
            ),
            "hidden_a_data": (
                "INSERT INTO plans VALUES (1,'Pro');"
                "INSERT INTO invoices VALUES (1,1,'2025-03-01',80),(2,1,'2025-03-15',20),(3,1,'2025-05-01',60);"
            ),
        },
        {
            "title": "Consecutive Active Day Streaks (Gaps and Islands)",
            "concept_tag": "sql_gaps_islands",
            "concept_tags": ["sql_window", "gaps_and_islands"],
            "difficulty_level": 5,
            "estimated_minutes": 12,
            "order_sensitive": False,
            "statement": "SQLite dialect. Given user daily login records (duplicates possible), find each user's longest streak of consecutive calendar days. Output: user_id, max_streak.",
            "reference_solution": (
                "WITH d AS (SELECT DISTINCT user_id, login_date FROM logins),"
                "g AS (SELECT user_id, login_date, "
                "  JULIANDAY(login_date) - ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY login_date) AS grp "
                "  FROM d),"
                "s AS (SELECT user_id, grp, COUNT(*) AS streak FROM g GROUP BY user_id, grp) "
                "SELECT user_id, MAX(streak) AS max_streak FROM s GROUP BY user_id;"
            ),
            "approach_notes": "Deduplicate (user_id, login_date), then subtract ROW_NUMBER() from JULIANDAY(login_date) to group contiguous islands.",
            "schema_sql": (
                "CREATE TABLE users (user_id INT PRIMARY KEY, email TEXT);"
                "CREATE TABLE logins (id INT PRIMARY KEY, user_id INT, login_date TEXT);"
                "CREATE TABLE devices (device_id INT PRIMARY KEY, user_id INT);"
            ),
            "sample_data": (
                "INSERT INTO users VALUES (1,'a@x.com'),(2,'b@x.com');"
                "INSERT INTO logins VALUES (1,1,'2025-01-01'),(2,1,'2025-01-02'),(3,1,'2025-01-02'),(4,1,'2025-01-03'),(5,1,'2025-01-06'),(6,2,'2025-01-01');"
            ),
            "hidden_a_data": (
                "INSERT INTO users VALUES (1,'x'),(2,'y');"
                "INSERT INTO logins VALUES (1,1,'2025-01-10'),(2,1,'2025-01-12'),(3,1,'2025-01-13'),(4,2,'2025-01-01'),(5,2,'2025-01-01');"
            ),
        },
        {
            "title": "Org Chart Depth Using Recursive CTE",
            "concept_tag": "sql_recursive_cte",
            "concept_tags": ["sql_cte", "recursion", "hierarchy"],
            "difficulty_level": 5,
            "estimated_minutes": 12,
            "order_sensitive": False,
            "statement": "SQLite dialect. Return every employee with their depth in the management hierarchy (CEO with manager_id NULL has depth 0). Output: emp_id, depth.",
            "reference_solution": (
                "WITH RECURSIVE tree AS ("
                "  SELECT emp_id, manager_id, 0 AS depth FROM employees WHERE manager_id IS NULL "
                "  UNION ALL "
                "  SELECT e.emp_id, e.manager_id, t.depth + 1 "
                "  FROM employees e JOIN tree t ON e.manager_id = t.emp_id"
                ") SELECT emp_id, depth FROM tree;"
            ),
            "approach_notes": "Anchor at manager_id IS NULL with depth 0 and recurse down e.manager_id = t.emp_id.",
            "schema_sql": (
                "CREATE TABLE departments (dept_id INT PRIMARY KEY, dept_name TEXT);"
                "CREATE TABLE employees (emp_id INT PRIMARY KEY, manager_id INT, dept_id INT, name TEXT);"
                "CREATE TABLE locations (loc_id INT PRIMARY KEY, city TEXT);"
            ),
            "sample_data": (
                "INSERT INTO employees VALUES (1,NULL,1,'CEO'),(2,1,1,'VP'),(3,2,1,'Mgr'),(4,3,1,'IC');"
            ),
            "hidden_a_data": (
                "INSERT INTO employees VALUES (1,NULL,1,'A'),(2,NULL,1,'B'),(3,1,1,'C'),(4,3,1,'D');"
            ),
        },
        {
            "title": "Uninvoiced Shipments With NULL Traps",
            "concept_tag": "sql_anti_join_null",
            "concept_tags": ["sql_anti_join", "null_handling"],
            "difficulty_level": 4,
            "estimated_minutes": 10,
            "order_sensitive": False,
            "statement": "SQLite dialect. Return shipment_id of all dispatched shipments that have no matching row in invoices. Note: invoices.shipment_id may contain NULLs. Output: shipment_id.",
            "reference_solution": (
                "SELECT s.shipment_id FROM shipments s "
                "WHERE s.status = 'dispatched' AND NOT EXISTS ("
                "  SELECT 1 FROM invoices i WHERE i.shipment_id = s.shipment_id"
                ");"
            ),
            "approach_notes": "Use NOT EXISTS (or LEFT JOIN ... IS NULL) instead of NOT IN, because a NULL in invoices.shipment_id breaks NOT IN.",
            "schema_sql": (
                "CREATE TABLE carriers (carrier_id INT PRIMARY KEY, name TEXT);"
                "CREATE TABLE shipments (shipment_id INT PRIMARY KEY, carrier_id INT, status TEXT);"
                "CREATE TABLE invoices (invoice_id INT PRIMARY KEY, shipment_id INT, amount REAL);"
            ),
            "sample_data": (
                "INSERT INTO shipments VALUES (1,1,'dispatched'),(2,1,'dispatched'),(3,1,'draft');"
                "INSERT INTO invoices VALUES (10,1,500),(11,NULL,200);"
            ),
            "hidden_a_data": (
                "INSERT INTO shipments VALUES (1,1,'dispatched'),(2,1,'dispatched');"
                "INSERT INTO invoices VALUES (10,NULL,100),(11,NULL,50);"
            ),
        },
        {
            "title": "Clinic Visits Conditional Pivot",
            "concept_tag": "sql_conditional_pivot",
            "concept_tags": ["sql_aggregation", "pivot"],
            "difficulty_level": 4,
            "estimated_minutes": 10,
            "order_sensitive": False,
            "statement": "SQLite dialect. For every clinic (including clinics with zero visits), pivot visit counts by status: completed_cnt, cancelled_cnt, noshow_cnt. Output: clinic_id, completed_cnt, cancelled_cnt, noshow_cnt.",
            "reference_solution": (
                "SELECT c.clinic_id, "
                "COALESCE(SUM(CASE WHEN v.status = 'completed' THEN 1 ELSE 0 END), 0) AS completed_cnt, "
                "COALESCE(SUM(CASE WHEN v.status = 'cancelled' THEN 1 ELSE 0 END), 0) AS cancelled_cnt, "
                "COALESCE(SUM(CASE WHEN v.status = 'no_show' THEN 1 ELSE 0 END), 0) AS noshow_cnt "
                "FROM clinics c LEFT JOIN visits v ON v.clinic_id = c.clinic_id "
                "GROUP BY c.clinic_id;"
            ),
            "approach_notes": "LEFT JOIN from clinics to visits and use conditional SUM(CASE ...) so zero-visit clinics appear with 0.",
            "schema_sql": (
                "CREATE TABLE clinics (clinic_id INT PRIMARY KEY, city TEXT);"
                "CREATE TABLE patients (patient_id INT PRIMARY KEY, name TEXT);"
                "CREATE TABLE visits (visit_id INT PRIMARY KEY, clinic_id INT, patient_id INT, status TEXT);"
            ),
            "sample_data": (
                "INSERT INTO clinics VALUES (1,'NYC'),(2,'LA');"
                "INSERT INTO visits VALUES (1,1,1,'completed'),(2,1,2,'cancelled'),(3,1,3,'no_show');"
            ),
            "hidden_a_data": (
                "INSERT INTO clinics VALUES (10,'A'),(20,'B');"
                "INSERT INTO visits VALUES (1,10,1,'completed'),(2,10,2,'completed');"
            ),
        },
        {
            "title": "Latest Contact Snapshot Per Email",
            "concept_tag": "sql_dedupe_latest",
            "concept_tags": ["sql_window", "row_number", "deduplication"],
            "difficulty_level": 4,
            "estimated_minutes": 10,
            "order_sensitive": False,
            "statement": "SQLite dialect. Return the single latest contact row per lowercased email ordered by updated_at DESC, contact_id DESC. Output: email_norm, contact_id, stage.",
            "reference_solution": (
                "WITH r AS ("
                "  SELECT LOWER(TRIM(email)) AS email_norm, contact_id, stage, "
                "  ROW_NUMBER() OVER (PARTITION BY LOWER(TRIM(email)) ORDER BY updated_at DESC, contact_id DESC) AS rn "
                "  FROM contacts WHERE email IS NOT NULL"
                ") SELECT email_norm, contact_id, stage FROM r WHERE rn = 1;"
            ),
            "approach_notes": "Normalize email via LOWER(TRIM(email)) and break timestamp ties deterministically with contact_id DESC.",
            "schema_sql": (
                "CREATE TABLE accounts (account_id INT PRIMARY KEY, name TEXT);"
                "CREATE TABLE contacts (contact_id INT PRIMARY KEY, account_id INT, email TEXT, stage TEXT, updated_at TEXT);"
                "CREATE TABLE owners (owner_id INT PRIMARY KEY, name TEXT);"
            ),
            "sample_data": (
                "INSERT INTO contacts VALUES (1,1,'A@X.com','lead','2025-01-01'),(2,1,'a@x.com','qualified','2025-01-02'),(3,1,'b@x.com','lead','2025-01-01');"
            ),
            "hidden_a_data": (
                "INSERT INTO contacts VALUES (10,1,'x@y.com','new','2025-05-01'),(11,1,' X@Y.COM ','won','2025-05-01'),(12,1,NULL,'skip','2025-06-01');"
            ),
        },
        {
            "title": "Signup Cohort Week-1 Retention",
            "concept_tag": "sql_cohort_retention",
            "concept_tags": ["sql_cohort", "date_math", "aggregation"],
            "difficulty_level": 5,
            "estimated_minutes": 12,
            "order_sensitive": False,
            "statement": "SQLite dialect. For each signup_month (YYYY-MM), compute total users signed up and how many placed an order between 7 and 13 days after signup (inclusive). Output: signup_month, cohort_size, retained_w1.",
            "reference_solution": (
                "SELECT SUBSTR(u.signup_date,1,7) AS signup_month, "
                "COUNT(DISTINCT u.user_id) AS cohort_size, "
                "COUNT(DISTINCT CASE WHEN CAST(JULIANDAY(o.order_date) - JULIANDAY(u.signup_date) AS INT) BETWEEN 7 AND 13 THEN u.user_id END) AS retained_w1 "
                "FROM users u LEFT JOIN orders o ON o.user_id = u.user_id "
                "GROUP BY signup_month;"
            ),
            "approach_notes": "Use COUNT(DISTINCT CASE ...) after LEFT JOIN so multiple orders in week 1 count a user once.",
            "schema_sql": (
                "CREATE TABLE users (user_id INT PRIMARY KEY, signup_date TEXT);"
                "CREATE TABLE orders (order_id INT PRIMARY KEY, user_id INT, order_date TEXT);"
                "CREATE TABLE campaigns (camp_id INT PRIMARY KEY, channel TEXT);"
            ),
            "sample_data": (
                "INSERT INTO users VALUES (1,'2025-01-01'),(2,'2025-01-01'),(3,'2025-02-01');"
                "INSERT INTO orders VALUES (1,1,'2025-01-08'),(2,1,'2025-01-10'),(3,2,'2025-01-02'),(4,3,'2025-02-14');"
            ),
            "hidden_a_data": (
                "INSERT INTO users VALUES (1,'2025-03-01'),(2,'2025-03-01');"
                "INSERT INTO orders VALUES (1,1,'2025-03-07'),(2,2,'2025-03-15');"
            ),
        },
        {
            "title": "3-Period Moving Average Demand",
            "concept_tag": "sql_moving_average",
            "concept_tags": ["sql_window", "moving_avg"],
            "difficulty_level": 4,
            "estimated_minutes": 10,
            "order_sensitive": True,
            "statement": "SQLite dialect. For each SKU, calculate the 3-row trailing moving average of units sold ordered by sale_date (include partial windows at the start). Round to 2 decimals. Output: sku, sale_date, moving_avg.",
            "reference_solution": (
                "SELECT sku, sale_date, "
                "ROUND(AVG(units) OVER (PARTITION BY sku ORDER BY sale_date ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 2) AS moving_avg "
                "FROM daily_sales ORDER BY sku, sale_date;"
            ),
            "approach_notes": "Use ROWS BETWEEN 2 PRECEDING AND CURRENT ROW inside AVG() OVER (...).",
            "schema_sql": (
                "CREATE TABLE skus (sku TEXT PRIMARY KEY, category TEXT);"
                "CREATE TABLE daily_sales (id INT PRIMARY KEY, sku TEXT, sale_date TEXT, units INT);"
                "CREATE TABLE warehouses (wh_id INT PRIMARY KEY, region TEXT);"
            ),
            "sample_data": (
                "INSERT INTO daily_sales VALUES (1,'A','2025-01-01',10),(2,'A','2025-01-02',20),(3,'A','2025-01-03',30),(4,'A','2025-01-04',40);"
            ),
            "hidden_a_data": (
                "INSERT INTO daily_sales VALUES (1,'X','2025-01-01',5),(2,'Y','2025-01-01',0),(3,'Y','2025-01-02',10),(4,'Y','2025-01-03',20);"
            ),
        },
        {
            "title": "Category Share of Total Revenue",
            "concept_tag": "sql_percent_of_total",
            "concept_tags": ["sql_window", "share_pct"],
            "difficulty_level": 4,
            "estimated_minutes": 10,
            "order_sensitive": False,
            "statement": "SQLite dialect. Compute each product category's percentage share of overall paid revenue, rounded to 2 decimal places. Output: category, rev_pct.",
            "reference_solution": (
                "WITH cat AS ("
                "  SELECT p.category, SUM(oi.qty * oi.unit_price) AS rev "
                "  FROM order_items oi JOIN products p ON p.product_id = oi.product_id "
                "  GROUP BY p.category"
                ") SELECT category, ROUND(100.0 * rev / SUM(rev) OVER (), 2) AS rev_pct FROM cat;"
            ),
            "approach_notes": "Multiply by 100.0 to avoid integer division and divide by SUM(rev) OVER ().",
            "schema_sql": (
                "CREATE TABLE products (product_id INT PRIMARY KEY, category TEXT);"
                "CREATE TABLE order_items (id INT PRIMARY KEY, product_id INT, qty INT, unit_price REAL);"
                "CREATE TABLE stores (store_id INT PRIMARY KEY, city TEXT);"
            ),
            "sample_data": (
                "INSERT INTO products VALUES (1,'Books'),(2,'Tech');"
                "INSERT INTO order_items VALUES (1,1,2,25.0),(2,2,1,150.0);"
            ),
            "hidden_a_data": (
                "INSERT INTO products VALUES (1,'A'),(2,'B'),(3,'C');"
                "INSERT INTO order_items VALUES (1,1,1,100),(2,2,1,100),(3,3,1,200);"
            ),
        },
        {
            "title": "Median Response Time Per Queue",
            "concept_tag": "sql_window_median",
            "concept_tags": ["sql_window", "median", "percentile"],
            "difficulty_level": 5,
            "estimated_minutes": 12,
            "order_sensitive": False,
            "statement": "SQLite dialect. Compute the median resolution_mins per support queue (average of the two middle values when count is even). Round to 2 decimals. Output: queue_name, median_mins.",
            "reference_solution": (
                "WITH ranked AS ("
                "  SELECT queue_name, resolution_mins, "
                "  ROW_NUMBER() OVER (PARTITION BY queue_name ORDER BY resolution_mins) AS rn, "
                "  COUNT(*) OVER (PARTITION BY queue_name) AS cnt "
                "  FROM tickets WHERE resolution_mins IS NOT NULL"
                ") SELECT queue_name, ROUND(AVG(CAST(resolution_mins AS REAL)), 2) AS median_mins "
                "FROM ranked WHERE rn IN ((cnt + 1) / 2, (cnt + 2) / 2) "
                "GROUP BY queue_name;"
            ),
            "approach_notes": "Filter rn IN ((cnt+1)/2, (cnt+2)/2) using integer division and average those 1 or 2 rows.",
            "schema_sql": (
                "CREATE TABLE queues (queue_id INT PRIMARY KEY, queue_name TEXT);"
                "CREATE TABLE tickets (ticket_id INT PRIMARY KEY, queue_name TEXT, resolution_mins INT);"
                "CREATE TABLE agents (agent_id INT PRIMARY KEY, name TEXT);"
            ),
            "sample_data": (
                "INSERT INTO tickets VALUES (1,'Billing',10),(2,'Billing',20),(3,'Billing',30),(4,'Tech',10),(5,'Tech',20),(6,'Tech',30),(7,'Tech',40);"
            ),
            "hidden_a_data": (
                "INSERT INTO tickets VALUES (1,'Solo',42),(2,'Nulls',NULL),(3,'Nulls',10),(4,'Nulls',30);"
            ),
        },
        {
            "title": "Sessionize Clickstream By 30-Minute Gap",
            "concept_tag": "sql_sessionization",
            "concept_tags": ["sql_window", "sessionization", "lag"],
            "difficulty_level": 5,
            "estimated_minutes": 12,
            "order_sensitive": False,
            "statement": "SQLite dialect. Events for a user belong to a new session whenever the gap from the previous event exceeds 30 minutes (ts_min is integer minutes since epoch). Output each user's total session count: user_id, session_cnt.",
            "reference_solution": (
                "WITH gaps AS ("
                "  SELECT user_id, ts_min, "
                "  CASE WHEN LAG(ts_min) OVER (PARTITION BY user_id ORDER BY ts_min) IS NULL "
                "       OR ts_min - LAG(ts_min) OVER (PARTITION BY user_id ORDER BY ts_min) > 30 "
                "  THEN 1 ELSE 0 END AS is_new "
                "  FROM events"
                ") SELECT user_id, SUM(is_new) AS session_cnt FROM gaps GROUP BY user_id;"
            ),
            "approach_notes": "Flag the first event or any event with gap > 30 as is_new=1, then SUM(is_new) per user.",
            "schema_sql": (
                "CREATE TABLE visitors (user_id INT PRIMARY KEY, country TEXT);"
                "CREATE TABLE events (event_id INT PRIMARY KEY, user_id INT, ts_min INT, page TEXT);"
                "CREATE TABLE pages (page TEXT PRIMARY KEY, section TEXT);"
            ),
            "sample_data": (
                "INSERT INTO events VALUES (1,1,0,'/'),(2,1,10,'/a'),(3,1,45,'/b'),(4,1,75,'/c'),(5,2,100,'/');"
            ),
            "hidden_a_data": (
                "INSERT INTO events VALUES (1,1,0,'a'),(2,1,30,'b'),(3,1,61,'c');"
            ),
        },
        {
            "title": "Team SLA Breach Percentage",
            "concept_tag": "sql_sla_breach_rate",
            "concept_tags": ["sql_joins", "aggregation", "sla"],
            "difficulty_level": 4,
            "estimated_minutes": 10,
            "order_sensitive": False,
            "statement": "SQLite dialect. Join tickets with sla_targets by priority. A closed ticket breaches SLA if resolution_hours > target_hours. Return breach percentage (0..100, rounded to 2 decimals) for every team with closed tickets. Output: team_id, breach_pct.",
            "reference_solution": (
                "SELECT t.team_id, "
                "ROUND(100.0 * SUM(CASE WHEN t.resolution_hours > s.target_hours THEN 1 ELSE 0 END) / COUNT(*), 2) AS breach_pct "
                "FROM tickets t JOIN sla_targets s ON s.priority = t.priority "
                "WHERE t.status = 'closed' GROUP BY t.team_id;"
            ),
            "approach_notes": "Only closed tickets enter the denominator; join sla_targets on priority.",
            "schema_sql": (
                "CREATE TABLE teams (team_id INT PRIMARY KEY, team_name TEXT);"
                "CREATE TABLE sla_targets (priority TEXT PRIMARY KEY, target_hours INT);"
                "CREATE TABLE tickets (ticket_id INT PRIMARY KEY, team_id INT, priority TEXT, status TEXT, resolution_hours INT);"
            ),
            "sample_data": (
                "INSERT INTO sla_targets VALUES ('P1',4),('P2',24);"
                "INSERT INTO tickets VALUES (1,1,'P1','closed',6),(2,1,'P2','closed',10),(3,1,'P1','open',50),(4,2,'P2','closed',24);"
            ),
            "hidden_a_data": (
                "INSERT INTO sla_targets VALUES ('P1',2),('P2',8);"
                "INSERT INTO tickets VALUES (1,10,'P1','closed',2),(2,10,'P1','closed',3),(3,20,'P2','closed',9);"
            ),
        },
    ]


def main() -> int:
    raw = _build_problems()
    out: list[dict] = []
    for p in raw:
        sample_setup = p["schema_sql"] + p["sample_data"]
        hidden_a_setup = p["schema_sql"] + p["hidden_a_data"]
        s_res = execute_readonly_sqlite(p["reference_solution"], sample_setup)
        h_res = execute_readonly_sqlite(p["reference_solution"], hidden_a_setup)
        if not s_res.ok or not h_res.ok:
            raise RuntimeError(f"Reference failed on {p['title']}: sample={s_res.error} hidden={h_res.error}")

        out.append(
            {
                "track": "data_analyst",
                "category": "data_analysis",
                "problem_type": "sql",
                "slot": "sql",
                "language": "sqlite_sql",
                "estimated_minutes": p["estimated_minutes"],
                "concept_tag": p["concept_tag"],
                "concept_tags": p["concept_tags"],
                "difficulty": "hard" if p["difficulty_level"] >= 5 else "medium",
                "difficulty_level": p["difficulty_level"],
                "primary_skill": "SQL",
                "title": p["title"],
                "statement": p["statement"],
                "input_format": "SQLite in-memory database (read-only). Write one SELECT or WITH query.",
                "output_format": "Result rows compared by column position (NULL-aware).",
                "constraints": "Single SELECT/WITH statement; 3 second limit; no PRAGMA/ATTACH/DDL/DML.",
                "starter_code": "",
                "reference_solution": p["reference_solution"],
                "approach_notes": p["approach_notes"],
                "order_sensitive": p["order_sensitive"],
                "sample_cases": [{"input": sample_setup, "output": json.dumps([list(r) for r in s_res.rows])}],
                "hidden_cases": [{"input": hidden_a_setup, "output": json.dumps([list(r) for r in h_res.rows])}],
                "datasets": [
                    {"name": "sample", "visibility": "sample", "setup_sql": sample_setup},
                    {"name": "hidden_a", "visibility": "hidden", "setup_sql": hidden_a_setup},
                ],
            }
        )

    out_path = _ROOT / "data" / "seed_sql_slot.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Wrote {len(out)} verified SQL slot problems to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
