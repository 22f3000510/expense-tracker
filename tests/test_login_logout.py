import os

import pytest

from database import db

LOGIN_TEMPLATE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "templates",
    "login.html",
)

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
INVALID_ERROR = b"Invalid email or password."


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()
    db.seed_db()  # provides demo@spendly.com / demo123
    # Import after patching so app.py's startup init/seed hits the temp DB.
    from app import app as flask_app

    flask_app.config.update(TESTING=True)
    return flask_app


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, email=DEMO_EMAIL, password=DEMO_PASSWORD, follow=False):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=follow,
    )


def session_data(client):
    """Session contents, ignoring Flask's internal flash storage."""
    with client.session_transaction() as sess:
        return {k: v for k, v in sess.items() if k != "_flashes"}


# ------------------------------------------------------------------ #
# GET /login                                                          #
# ------------------------------------------------------------------ #


def test_get_login_renders_form_with_url_for_action(client):
    resp = client.get("/login")
    assert resp.status_code == 200
    assert b'action="/login"' in resp.data  # rendered by url_for

    with open(LOGIN_TEMPLATE, encoding="utf-8") as f:
        source = f.read()
    assert "url_for('login')" in source
    assert 'action="/login"' not in source


def test_get_login_while_signed_in_redirects_to_landing(client):
    login(client)
    resp = client.get("/login")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")


# ------------------------------------------------------------------ #
# POST /login — success                                               #
# ------------------------------------------------------------------ #


def test_login_success_redirects_to_landing(client):
    resp = login(client)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")


def test_login_success_shows_welcome_and_signed_in_navbar(client):
    resp = login(client, follow=True)
    assert resp.status_code == 200
    assert resp.data.count(b"Welcome back, Demo User.") == 1
    assert b'class="nav-user">Demo User<' in resp.data
    assert b">Sign out</a>" in resp.data
    assert b">Sign in</a>" not in resp.data
    assert b">Get started</a>" not in resp.data


def test_login_email_is_case_insensitive(client):
    resp = login(client, email="  DEMO@Spendly.com ")
    assert resp.status_code == 302
    assert "user_id" in session_data(client)


def test_session_holds_only_user_id_and_name(client):
    login(client)
    data = session_data(client)
    user = db.get_user_by_email(DEMO_EMAIL)

    assert set(data) == {"user_id", "user_name"}
    assert data["user_id"] == user["id"]
    assert data["user_name"] == "Demo User"
    for value in data.values():
        assert DEMO_PASSWORD not in str(value)
        assert user["password_hash"] not in str(value)


def test_login_clears_preexisting_session_keys(client):
    with client.session_transaction() as sess:
        sess["stale"] = "x"
    login(client)
    assert "stale" not in session_data(client)


# ------------------------------------------------------------------ #
# POST /login — failure                                               #
# ------------------------------------------------------------------ #


def test_wrong_password_rerenders_with_generic_error(client):
    resp = login(client, password="wrong-password")
    assert resp.status_code == 401
    assert INVALID_ERROR in resp.data
    assert b"auth-error" in resp.data
    assert b'value="demo@spendly.com"' in resp.data
    assert b"wrong-password" not in resp.data
    assert "user_id" not in session_data(client)


@pytest.mark.parametrize("email", ["nobody@example.com", "", "not-an-email"])
def test_unknown_or_malformed_email_gets_same_error(client, email):
    resp = login(client, email=email)
    assert resp.status_code == 401
    assert INVALID_ERROR in resp.data
    assert "user_id" not in session_data(client)


# ------------------------------------------------------------------ #
# GET /logout                                                         #
# ------------------------------------------------------------------ #


def test_logout_clears_session_and_redirects(client):
    login(client)
    resp = client.get("/logout")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")
    assert session_data(client) == {}


def test_logout_shows_message_once_and_signed_out_navbar(client):
    login(client, follow=True)
    resp = client.get("/logout", follow_redirects=True)
    assert resp.status_code == 200
    assert resp.data.count(b"You have been signed out.") == 1
    assert b">Sign in</a>" in resp.data
    assert b">Get started</a>" in resp.data
    assert b">Sign out</a>" not in resp.data


def test_logout_when_signed_out_still_redirects(client):
    resp = client.get("/logout")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")
    assert client.get("/logout", follow_redirects=True).status_code == 200


# ------------------------------------------------------------------ #
# Integration with registration                                       #
# ------------------------------------------------------------------ #


def test_register_then_login(client):
    client.post(
        "/register",
        data={
            "name": "New User",
            "email": "new@example.com",
            "password": "password123",
        },
    )
    page = client.get("/login")
    assert page.data.count(b"Account created, please sign in.") == 1
    assert b"flash-container" not in page.data  # shown in the card, not banner

    resp = login(client, email="new@example.com", password="password123")
    assert resp.status_code == 302
    assert session_data(client)["user_name"] == "New User"


def test_user_name_is_escaped_in_navbar_and_flash(client):
    client.post(
        "/register",
        data={
            "name": "<b>x</b>",
            "email": "xss@example.com",
            "password": "password123",
        },
    )
    client.get("/login")  # consume the "Account created" flash
    resp = login(client, email="xss@example.com", password="password123", follow=True)
    assert b"&lt;b&gt;x&lt;/b&gt;" in resp.data
    assert b"<b>x</b>" not in resp.data
