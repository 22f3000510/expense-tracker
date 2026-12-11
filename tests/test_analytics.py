import os
import re
from datetime import date

import pytest

from database import db

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANALYTICS_TEMPLATE = os.path.join(BASE_DIR, "templates", "analytics.html")
ANALYTICS_CSS = os.path.join(BASE_DIR, "static", "css", "analytics.css")
HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()
    db.seed_db()  # demo@spendly.com / demo123, 8 expenses this month (₹4,951.24)
    from app import app as flask_app

    flask_app.config.update(TESTING=True)
    return flask_app


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, email="demo@spendly.com", password="demo123"):
    client.post("/login", data={"email": email, "password": password})
    return client


def add_expense(user_id, amount, category, day, description="Test"):
    conn = db.get_db()
    try:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, day.isoformat(), description),
        )
        conn.commit()
    finally:
        conn.close()


def last_month_day():
    first = date.today().replace(day=1)
    return (
        first.replace(year=first.year - 1, month=12)
        if first.month == 1
        else first.replace(month=first.month - 1)
    )


def demo_id():
    return db.get_user_by_email("demo@spendly.com")["id"]


# ---------- Access ----------


def test_analytics_redirects_to_login_when_signed_out(client):
    resp = client.get("/analytics")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_analytics_returns_200_when_signed_in(client):
    assert login(client).get("/analytics").status_code == 200


def test_profile_has_button_to_analytics(client):
    html = login(client).get("/profile").data.decode()
    assert 'href="/analytics"' in html
    assert "View analytics" in html


def test_analytics_links_back_to_profile(client):
    html = login(client).get("/analytics").data.decode()
    assert 'href="/profile"' in html


# ---------- Content from the database ----------


def test_analytics_shows_month_stats(client):
    html = login(client).get("/analytics").data.decode()
    assert html.count('class="profile-panel stat-card"') == 3
    assert "₹4,951.24" in html
    assert ">8<" in html
    assert "₹618.90" in html  # 4951.24 / 8 = 618.905, float rounds down


def test_analytics_without_last_month_says_so(client):
    html = login(client).get("/analytics").data.decode()
    assert "No spending in" in html


def test_analytics_month_over_month_change(client):
    add_expense(demo_id(), 4951.24 / 2, "Food", last_month_day())
    html = login(client).get("/analytics").data.decode()
    assert "+100% vs last month" in html  # spending doubled


def test_analytics_largest_expenses_ordered(client):
    html = login(client).get("/analytics").data.decode()
    section = html.split('class="largest-list"')[1].split("</ul>")[0]
    assert (
        section.index("New shoes")
        < section.index("Electricity bill")
        < section.index("Movie tickets")
    )


def test_analytics_category_table(client):
    html = login(client).get("/analytics").data.decode()
    table = html.split('class="transactions category-table"')[1].split("</table>")[0]
    assert table.count("<tr>") == 8  # header + 7 categories
    assert 'class="category-badge cat-shopping"' in table
    assert "₹1,899.99" in table


def test_analytics_charts_render(client):
    html = login(client).get("/analytics").data.decode()
    assert 'class="line-path"' in html
    assert html.count('class="bar"') == 1  # only this month has spending
    for month in ("Jan", "Jun", "Dec"):
        assert f">{month}</text>" in html


def test_analytics_only_shows_own_expenses(client):
    db.create_user("Other Person", "other@example.com", "password123")
    add_expense(demo_id(), 99999, "Bills", date.today(), "Not yours")
    html = (
        login(client, "other@example.com", "password123")
        .get("/analytics")
        .data.decode()
    )
    assert "Not yours" not in html
    assert "No expenses this month yet." in html
    assert "₹0.00" in html


def test_deleted_user_session_is_sent_to_login(client):
    login(client)
    with client.session_transaction() as sess:
        sess["user_id"] = 99999
    resp = client.get("/analytics")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_analytics_template_and_css_have_no_hex_or_inline_styles():
    with open(ANALYTICS_TEMPLATE, encoding="utf-8") as f:
        template = f.read()
    with open(ANALYTICS_CSS, encoding="utf-8") as f:
        css = f.read()
    assert not HEX_RE.search(template)
    assert "style=" not in template
    assert "<style" not in template
    assert not HEX_RE.search(css)


def test_january_compares_with_previous_december(app):
    from app import build_analytics

    uid = db.create_user("New Year", "jan@example.com", "password123")  # no seed rows
    add_expense(uid, 100, "Food", date(2026, 12, 20))
    add_expense(uid, 150, "Food", date(2027, 1, 5))
    data = build_analytics(uid, {"name": "Demo User"}, date(2027, 1, 15))
    assert data["prev_month_name"] == "December 2026"
    assert data["stats"][0]["change"] == 50
    assert data["categories"][0]["change"] == 50


def test_category_change_column(client):
    add_expense(demo_id(), 1000, "Food", last_month_day())
    html = login(client).get("/analytics").data.decode()
    table = html.split('class="transactions category-table"')[1].split("</table>")[0]
    food_row = table.split("cat-food")[1].split("</tr>")[0]
    assert "-43%" in food_row  # 571.25 vs 1000
    assert "New" in table.split("cat-shopping")[1].split("</tr>")[0]
