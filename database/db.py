import os
import sqlite3
from datetime import date

from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "expense_tracker.db")

CATEGORIES = (
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS expenses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    amount      REAL NOT NULL,
    category    TEXT NOT NULL,
    date        TEXT NOT NULL,
    description TEXT,
    created_at  TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users(id)
);
"""

# (day of current month, amount, category, description)
SAMPLE_EXPENSES = (
    (1, 1200.00, "Bills", "Electricity bill"),
    (3, 250.50, "Food", "Groceries"),
    (5, 80.00, "Transport", "Metro card top-up"),
    (8, 450.00, "Health", "Pharmacy"),
    (12, 600.00, "Entertainment", "Movie tickets"),
    (15, 1899.99, "Shopping", "New shoes"),
    (20, 320.75, "Food", "Dinner with friends"),
    (26, 150.00, "Other", None),
)


def get_db():
    """Return a SQLite connection with dict-like rows and FK enforcement."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create all tables if they do not exist. Safe to call repeatedly."""
    conn = get_db()
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()


def seed_db():
    """Insert a demo user and sample expenses, only if no users exist."""
    conn = get_db()
    try:
        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if user_count > 0:
            return

        cursor = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Demo User", "demo@spendly.com", generate_password_hash("demo123")),
        )
        user_id = cursor.lastrowid

        today = date.today()
        rows = [
            (user_id, amount, category, today.replace(day=day).isoformat(), description)
            for day, amount, category, description in SAMPLE_EXPENSES
        ]
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            rows,
        )
        conn.commit()
    finally:
        conn.close()


def get_user_by_email(email):
    """Return the users row matching email, or None. Caller normalises email."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, name, email, password_hash, created_at "
            "FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    finally:
        conn.close()


def create_user(name, email, password):
    """Hash the password, insert a new user and return its id.

    sqlite3.IntegrityError propagates if the email already exists.
    """
    conn = get_db()
    try:
        cursor = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email, generate_password_hash(password)),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def create_expense(user_id, amount, category, expense_date, description):
    """Insert one expense for a user and return its id.

    expense_date is an ISO 'YYYY-MM-DD' string; an empty description is stored as NULL.
    """
    conn = get_db()
    try:
        cursor = conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, expense_date, description or None),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def get_expense(user_id, expense_id):
    """Return one of the user's expenses, or None if it is missing or not theirs."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, amount, category, date, description FROM expenses "
            "WHERE id = ? AND user_id = ?",
            (expense_id, user_id),
        ).fetchone()
    finally:
        conn.close()


def update_expense(user_id, expense_id, amount, category, expense_date, description):
    """Update one of the user's expenses; return True if a row was updated.

    Ownership is part of the WHERE clause, so another user's expense is never
    touched. An empty description is stored as NULL.
    """
    conn = get_db()
    try:
        cursor = conn.execute(
            "UPDATE expenses SET amount = ?, category = ?, date = ?, description = ? "
            "WHERE id = ? AND user_id = ?",
            (amount, category, expense_date, description or None, expense_id, user_id),
        )
        conn.commit()
        return cursor.rowcount == 1
    finally:
        conn.close()


def remove_expense(user_id, expense_id):
    """Delete one of the user's expenses; return True if a row was deleted.

    Ownership is part of the WHERE clause, so another user's expense is never
    touched.
    """
    conn = get_db()
    try:
        cursor = conn.execute(
            "DELETE FROM expenses WHERE id = ? AND user_id = ?",
            (expense_id, user_id),
        )
        conn.commit()
        return cursor.rowcount == 1
    finally:
        conn.close()


# ------------------------------------------------------------------ #
# Profile and analytics queries                                       #
# Months are 'YYYY-MM' strings, years 'YYYY'; expense dates are ISO.  #
# ------------------------------------------------------------------ #


def _fetch_all(sql, params):
    conn = get_db()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def get_user_by_id(user_id):
    """Return id, name, email and created_at for a user, or None."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()


def get_month_summary(user_id, month):
    """Return (total, count) of a user's expenses in one month."""
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count "
            "FROM expenses WHERE user_id = ? AND substr(date, 1, 7) = ?",
            (user_id, month),
        ).fetchone()
        return row["total"], row["count"]
    finally:
        conn.close()


def get_category_totals(user_id, month):
    """Return category, total and count per category for one month, largest first."""
    return _fetch_all(
        "SELECT category, SUM(amount) AS total, COUNT(*) AS count "
        "FROM expenses WHERE user_id = ? AND substr(date, 1, 7) = ? "
        "GROUP BY category ORDER BY total DESC, category",
        (user_id, month),
    )


def _date_range_clause(date_from=None, date_to=None):
    """Return (sql, params) limiting `date` to an inclusive ISO range.

    The filter applies only when both bounds are given; otherwise ('', ()).
    Callers (app.resolve_date_filter) guarantee both bounds or neither, so a
    lone bound is deliberately ignored rather than treated as open-ended.
    """
    if date_from and date_to:
        return " AND date BETWEEN ? AND ?", (date_from, date_to)
    return "", ()


def get_summary(user_id, date_from=None, date_to=None):
    """Return (total, count) of a user's expenses, optionally within a date range."""
    clause, range_params = _date_range_clause(date_from, date_to)
    row = _fetch_all(
        "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count "
        "FROM expenses WHERE user_id = ?" + clause,
        (user_id, *range_params),
    )[0]
    return row["total"], row["count"]


def get_category_totals_between(user_id, date_from=None, date_to=None):
    """Return per-category total and count, largest first, optionally date-limited."""
    clause, range_params = _date_range_clause(date_from, date_to)
    return _fetch_all(
        "SELECT category, SUM(amount) AS total, COUNT(*) AS count "
        "FROM expenses WHERE user_id = ?" + clause + " "
        "GROUP BY category ORDER BY total DESC, category",
        (user_id, *range_params),
    )


def get_recent_expenses(user_id, limit=10, *, date_from=None, date_to=None):
    """Return a user's newest expenses, newest first, optionally date-limited."""
    clause, range_params = _date_range_clause(date_from, date_to)
    return _fetch_all(
        "SELECT id, amount, category, date, description FROM expenses "
        "WHERE user_id = ?" + clause + " ORDER BY date DESC, id DESC LIMIT ?",
        (user_id, *range_params, limit),
    )


def get_largest_expenses(user_id, month, limit=5):
    """Return a user's biggest expenses in one month, biggest first."""
    return _fetch_all(
        "SELECT id, amount, category, date, description FROM expenses "
        "WHERE user_id = ? AND substr(date, 1, 7) = ? "
        "ORDER BY amount DESC, date DESC LIMIT ?",
        (user_id, month, limit),
    )


def get_daily_totals(user_id, month):
    """Return date and total spent per day that has expenses in one month."""
    return _fetch_all(
        "SELECT date, SUM(amount) AS total FROM expenses "
        "WHERE user_id = ? AND substr(date, 1, 7) = ? "
        "GROUP BY date ORDER BY date",
        (user_id, month),
    )


def get_monthly_totals(user_id, year):
    """Return month ('01'..'12') and total spent per month that has expenses in one year."""
    return _fetch_all(
        "SELECT substr(date, 6, 2) AS month, SUM(amount) AS total FROM expenses "
        "WHERE user_id = ? AND substr(date, 1, 4) = ? "
        "GROUP BY month ORDER BY month",
        (user_id, year),
    )
