import os
import re

import pytest

from database import db

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_TEMPLATE = os.path.join(BASE_DIR, "templates", "profile.html")
PROFILE_CSS = os.path.join(BASE_DIR, "static", "css", "profile.css")
HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()
    db.seed_db()  # provides demo@spendly.com / demo123
    from app import app as flask_app

    flask_app.config.update(TESTING=True)
    return flask_app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def logged_in(client):
    client.post("/login", data={"email": "demo@spendly.com", "password": "demo123"})
    return client


def test_profile_redirects_to_login_when_signed_out(client):
    resp = client.get("/profile")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_profile_returns_200_when_signed_in(logged_in):
    assert logged_in.get("/profile").status_code == 200


def test_profile_shows_user_info_card(logged_in):
    html = logged_in.get("/profile").data
    assert b"profile-name" in html
    assert b"Demo User" in html
    assert b"demo@spendly.com" in html
    assert b"Member since" in html
    assert b">DU<" in html  # monogram initials


def test_profile_shows_three_summary_stats(logged_in):
    html = logged_in.get("/profile").data.decode()
    assert html.count('class="profile-stat"') >= 3
    assert "₹4,951.24" in html
    assert ">8<" in html
    assert ">Shopping<" in html


def test_profile_shows_transaction_table_rows(logged_in):
    html = logged_in.get("/profile").data.decode()
    tbody = html.split("<tbody>")[1].split("</tbody>")[0]
    assert tbody.count("<tr>") >= 3
    assert "Electricity bill" in tbody
    assert "₹1,899.99" in tbody


def test_category_badges_use_css_classes(logged_in):
    html = logged_in.get("/profile").data.decode()
    assert 'class="category-badge cat-food"' in html
    assert 'class="category-badge cat-shopping"' in html


def test_profile_shows_category_breakdown(logged_in):
    html = logged_in.get("/profile").data.decode()
    assert "Where your money went" in html
    assert html.count('class="legend-row') >= 3
    assert html.count('class="strip-segment') >= 3


def test_navbar_shows_signed_in_state(logged_in):
    html = logged_in.get("/profile").data
    assert b'class="nav-user">Demo User<' in html
    assert b">Sign out</a>" in html


def test_profile_template_and_css_have_no_hex_or_inline_styles():
    with open(PROFILE_TEMPLATE, encoding="utf-8") as f:
        template = f.read()
    with open(PROFILE_CSS, encoding="utf-8") as f:
        css = f.read()
    assert not HEX_RE.search(template)
    assert "style=" not in template
    assert "<style" not in template
    assert not HEX_RE.search(css)


def test_profile_reads_signed_in_users_data_from_db(client):
    db.create_user("Asha Rao", "asha@example.com", "password123")
    client.post("/login", data={"email": "asha@example.com", "password": "password123"})
    html = client.get("/profile").data.decode()
    assert "Asha Rao" in html
    assert ">AR<" in html
    assert "₹0.00" in html
    assert "None yet" in html
    assert "Electricity bill" not in html  # demo user's expenses stay private


def test_profile_shows_missing_description_placeholder(logged_in):
    assert "No description" in logged_in.get("/profile").data.decode()
