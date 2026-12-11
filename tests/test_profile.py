import os
import re
from datetime import date, timedelta

import pytest

from database import db

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_TEMPLATE = os.path.join(BASE_DIR, "templates", "profile.html")
PROFILE_CSS = os.path.join(BASE_DIR, "static", "css", "profile.css")
HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
SEED_TOTAL = "₹4,951.24"  # seed_db: 8 demo expenses, all in the current month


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


# ---------- Step 6: date filter ----------


def months_ago(day, months):
    """Call app.months_ago. Imported lazily: importing app runs init_db/seed_db,
    which must happen only after the fixture has pointed DB_PATH at a temp file."""
    from app import months_ago as app_months_ago

    return app_months_ago(day, months)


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


def demo_id():
    return db.get_user_by_email("demo@spendly.com")["id"]


def new_user(client, email="filter@example.com"):
    """Create and sign in a user with no expenses; return their id."""
    user_id = db.create_user("Filter User", email, "password123")
    client.post("/login", data={"email": email, "password": "password123"})
    return user_id


def profile_html(client, **params):
    return client.get("/profile", query_string=params).data.decode()


def stat_values(html):
    """Return the three summary stat values, in order."""
    return re.findall(r'class="profile-stat-value">([^<]*)<', html)


def table_body(html):
    return html.split("<tbody>")[1].split("</tbody>")[0]


def month_bounds(today):
    first = today.replace(day=1)
    next_first = (first + timedelta(days=32)).replace(day=1)
    return first, next_first - timedelta(days=1)


def test_no_params_shows_all_time(logged_in):
    add_expense(
        demo_id(), 100, "Food", date.today() - timedelta(days=400), "Ancient lunch"
    )
    html = profile_html(logged_in)
    assert "Ancient lunch" in table_body(html)
    assert stat_values(html)[:2] == ["₹5,051.24", "9"]
    assert "All time" in html


def test_this_month_preset_filters_all_sections(logged_in):
    first, last = month_bounds(date.today())
    add_expense(demo_id(), 999, "Health", first - timedelta(days=1), "Last month pills")
    html = profile_html(
        logged_in, date_from=first.isoformat(), date_to=last.isoformat()
    )
    assert stat_values(html)[:2] == [SEED_TOTAL, "8"]
    assert "Last month pills" not in table_body(html)
    assert "₹450.00" in html  # Health in the legend: seed only
    assert (
        "₹1,449.00" not in html
    )  # seed Health 450 + last month's 999 would sum to this


def test_last_3_months_window(logged_in):
    today = date.today()
    add_expense(demo_id(), 10, "Food", today - timedelta(days=80), "Inside three")
    add_expense(demo_id(), 10, "Food", today - timedelta(days=100), "Outside three")
    html = profile_html(
        logged_in, date_from=months_ago(today, 3).isoformat(), date_to=today.isoformat()
    )
    assert "Inside three" in html
    assert "Outside three" not in html


def test_last_6_months_window(logged_in):
    today = date.today()
    add_expense(demo_id(), 10, "Food", today - timedelta(days=170), "Inside six")
    add_expense(demo_id(), 10, "Food", today - timedelta(days=200), "Outside six")
    html = profile_html(
        logged_in, date_from=months_ago(today, 6).isoformat(), date_to=today.isoformat()
    )
    assert "Inside six" in html
    assert "Outside six" not in html


def test_preset_links_use_computed_ranges(logged_in):
    today = date.today()
    first, last = month_bounds(today)
    html = profile_html(logged_in)
    assert f"date_from={first.isoformat()}&amp;date_to={last.isoformat()}" in html
    assert (
        f"date_from={months_ago(today, 3).isoformat()}&amp;date_to={today.isoformat()}"
        in html
    )
    assert (
        f"date_from={months_ago(today, 6).isoformat()}&amp;date_to={today.isoformat()}"
        in html
    )


def test_all_time_link_has_no_query_params(logged_in):
    html = profile_html(logged_in)
    assert re.search(r'href="/profile">All Time</a>', html)


def test_custom_range_filters_stats_categories_transactions(client):
    user_id = new_user(client)
    add_expense(user_id, 120, "Food", date(2025, 1, 15), "January food")
    add_expense(user_id, 300, "Bills", date(2025, 3, 10), "March bill")
    add_expense(user_id, 50, "Transport", date(2025, 6, 1), "June bus")
    html = profile_html(client, date_from="2025-03-01", date_to="2025-03-31")
    assert stat_values(html) == ["₹300.00", "1", "Bills"]
    assert html.count('class="legend-row') == 1
    body = table_body(html)
    assert "March bill" in body
    assert "January food" not in body
    assert "June bus" not in body


def test_range_bounds_are_inclusive(client):
    user_id = new_user(client)
    add_expense(user_id, 10, "Food", date(2025, 3, 1), "First day")
    add_expense(user_id, 20, "Food", date(2025, 3, 31), "Last day")
    html = profile_html(client, date_from="2025-03-01", date_to="2025-03-31")
    assert stat_values(html)[:2] == ["₹30.00", "2"]


def test_reversed_range_flashes_and_falls_back(logged_in):
    html = profile_html(logged_in, date_from="2026-12-10", date_to="2026-12-01")
    assert "Start date must be before end date." in html
    assert stat_values(html)[:2] == [SEED_TOTAL, "8"]


@pytest.mark.parametrize(
    "date_from, date_to",
    [
        ("not-a-date", "2026-12-01"),
        ("2026-12-01", "not-a-date"),
        ("2026-13-40", "also-bad"),
    ],
)
def test_malformed_date_falls_back_silently(logged_in, date_from, date_to):
    resp = logged_in.get(
        "/profile", query_string={"date_from": date_from, "date_to": date_to}
    )
    assert resp.status_code == 200
    html = resp.data.decode()
    assert "Start date must be before end date." not in html
    assert stat_values(html)[:2] == [SEED_TOTAL, "8"]


def test_single_bound_is_ignored(logged_in):
    html = profile_html(logged_in, date_from="2999-01-01")
    assert stat_values(html)[:2] == [SEED_TOTAL, "8"]


def test_active_preset_is_highlighted(logged_in):
    html = profile_html(logged_in)
    active = re.findall(r'class="filter-preset is-active"[^>]*>([^<]+)</a>', html)
    assert active == ["All Time"]

    first, last = month_bounds(date.today())
    html = profile_html(
        logged_in, date_from=first.isoformat(), date_to=last.isoformat()
    )
    active = re.findall(r'class="filter-preset is-active"[^>]*>([^<]+)</a>', html)
    assert active == ["This Month"]


def test_custom_range_highlights_form(logged_in):
    html = profile_html(logged_in, date_from="2025-02-03", date_to="2025-04-05")
    assert 'class="filter-custom is-active"' in html
    assert "filter-preset is-active" not in html
    assert 'value="2025-02-03"' in html
    assert 'value="2025-04-05"' in html


def test_empty_range_shows_zero_state(logged_in):
    html = profile_html(logged_in, date_from="2000-01-01", date_to="2000-12-31")
    assert stat_values(html) == ["₹0.00", "0", "None yet"]
    assert html.count('class="legend-row') == 0
    assert html.count('class="strip-segment') == 0
    assert "No transactions in this period." in html


def test_amounts_keep_rupee_symbol_when_filtered(logged_in):
    first, last = month_bounds(date.today())
    html = profile_html(
        logged_in, date_from=first.isoformat(), date_to=last.isoformat()
    )
    assert stat_values(html)[0].startswith("₹")
    assert "₹" in table_body(html)


def test_months_ago_clamps_day():
    assert months_ago(date(2026, 5, 31), 3) == date(2026, 2, 28)
    assert months_ago(date(2024, 5, 31), 3) == date(2024, 2, 29)
    assert months_ago(date(2026, 2, 15), 6) == date(2025, 8, 15)


def test_profile_label_is_filter_neutral(logged_in):
    html = profile_html(logged_in)
    assert "Total spent" in html
    assert "Spent this month" not in html
