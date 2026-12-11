import re
import sqlite3
from datetime import date

import pytest
from werkzeug.security import check_password_hash

from database import db


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "test.db")
    monkeypatch.setattr(db, "DB_PATH", path)
    db.init_db()
    return path


def query(sql, params=()):
    conn = db.get_db()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def test_tables_exist(db_path):
    names = {
        r["name"] for r in query("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"users", "expenses"} <= names


def test_init_db_idempotent(db_path):
    db.init_db()
    db.init_db()
    names = {
        r["name"] for r in query("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"users", "expenses"} <= names


def test_seed_runs_once(db_path):
    db.seed_db()
    db.seed_db()
    assert query("SELECT COUNT(*) FROM users")[0][0] == 1
    assert query("SELECT COUNT(*) FROM expenses")[0][0] == 8
    categories = {r["category"] for r in query("SELECT category FROM expenses")}
    assert categories == set(db.CATEGORIES)


def test_seed_user_and_expense_fields(db_path):
    db.seed_db()
    user = query("SELECT * FROM users")[0]
    assert user["name"] == "Demo User"
    assert user["email"] == "demo@spendly.com"
    assert user["password_hash"] != "demo123"
    assert check_password_hash(user["password_hash"], "demo123")

    month_prefix = date.today().strftime("%Y-%m")
    for row in query("SELECT * FROM expenses"):
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["date"])
        assert row["date"].startswith(month_prefix)
        assert row["user_id"] == user["id"]


def test_row_access_by_name(db_path):
    db.seed_db()
    row = query("SELECT * FROM users")[0]
    assert isinstance(row, sqlite3.Row)
    assert row["email"] == "demo@spendly.com"


def test_foreign_keys_enabled(db_path):
    assert query("PRAGMA foreign_keys")[0][0] == 1


def test_duplicate_email_rejected(db_path):
    db.seed_db()
    conn = db.get_db()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                ("Other", "demo@spendly.com", "x"),
            )
    finally:
        conn.close()


def test_invalid_user_id_rejected(db_path):
    conn = db.get_db()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO expenses (user_id, amount, category, date) VALUES (?, ?, ?, ?)",
                (9999, 10.0, "Food", "2026-12-01"),
            )
    finally:
        conn.close()


def test_amount_stored_as_real(db_path):
    db.seed_db()
    types = {r[0] for r in query("SELECT typeof(amount) FROM expenses")}
    assert types == {"real"}
