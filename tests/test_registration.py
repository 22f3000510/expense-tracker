import os

import pytest
from werkzeug.security import check_password_hash

from database import db

TEMPLATE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "templates",
    "register.html",
)


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()
    db.seed_db()  # provides demo@spendly.com
    # Import after patching so app.py's startup init/seed hits the temp DB,
    # never the real expense_tracker.db.
    from app import app as flask_app

    flask_app.config.update(TESTING=True)
    return flask_app


@pytest.fixture
def client(app):
    return app.test_client()


def post(client, follow=False, **overrides):
    form = {"name": "Test User", "email": "test@example.com", "password": "password123"}
    form.update(overrides)
    return client.post("/register", data=form, follow_redirects=follow)


def user_count():
    conn = db.get_db()
    try:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        conn.close()


def test_get_register_renders_form(client):
    resp = client.get("/register")
    assert resp.status_code == 200
    assert b'action="/register"' in resp.data
    assert b'minlength="8"' in resp.data
    with open(TEMPLATE_PATH, encoding="utf-8") as f:
        source = f.read()
    assert "url_for('register')" in source
    assert 'action="/register"' not in source


def test_valid_registration_redirects_to_login_with_flash(client):
    resp = post(client)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")

    page = client.get("/login")
    assert b"Account created" in page.data
    assert b"auth-success" in page.data


def test_email_lowercased_and_name_trimmed(client):
    post(client, name="  Asha Rao  ", email="  New@Example.COM ")
    row = db.get_user_by_email("new@example.com")
    assert row is not None
    assert row["name"] == "Asha Rao"
    assert row["email"] == "new@example.com"


def test_password_is_hashed(client):
    post(client, password="supersecret")
    row = db.get_user_by_email("test@example.com")
    assert row["password_hash"] != "supersecret"
    assert row["password_hash"].startswith(("scrypt:", "pbkdf2:"))
    assert check_password_hash(row["password_hash"], "supersecret")


def test_duplicate_email_rejected_case_insensitive(client):
    before = user_count()
    resp = post(client, email="DEMO@Spendly.com")
    assert resp.status_code == 409
    assert b"auth-error" in resp.data
    assert b"already exists" in resp.data
    assert user_count() == before


def test_duplicate_caught_via_integrity_error(client, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "get_user_by_email", lambda email: None)
    before = user_count()
    resp = post(client, email="demo@spendly.com")
    assert resp.status_code == 409
    assert b"already exists" in resp.data
    assert user_count() == before


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": ""},
        {"name": "    "},
        {"name": "x" * 101},
        {"email": "bad-email"},
        {"email": "a@b"},
        {"password": "1234567"},
    ],
)
def test_invalid_input_rerenders_with_error(client, overrides):
    form = {"name": "Keep Name", "email": "keep@example.com", "password": "secretpw99"}
    form.update(overrides)
    before = user_count()

    resp = post(client, **form)

    assert resp.status_code == 400
    assert b"auth-error" in resp.data
    assert form["password"].encode() not in resp.data
    if "name" not in overrides:
        assert b'value="Keep Name"' in resp.data
    if "email" not in overrides:
        assert b'value="keep@example.com"' in resp.data
    assert user_count() == before


def test_password_of_exactly_eight_chars_accepted(client):
    resp = post(client, password="12345678")
    assert resp.status_code == 302
    assert db.get_user_by_email("test@example.com") is not None
