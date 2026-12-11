import os
import re
from datetime import date

import pytest

from database import db

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(BASE_DIR, "templates", "add_expense.html")
CSS = os.path.join(BASE_DIR, "static", "css", "add_expense.css")
HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()
    db.seed_db()
    from app import app as flask_app

    flask_app.config.update(TESTING=True)
    return flask_app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def user_id(client):
    """A fresh signed-in user with no expenses."""
    return new_user(client, "adder@example.com")


def new_user(client, email):
    uid = db.create_user("Adder User", email, "password123")
    client.post("/login", data={"email": email, "password": "password123"})
    return uid


def post(client, follow=False, **overrides):
    form = {
        "amount": "250.50",
        "category": "Food",
        "date": date.today().isoformat(),
        "description": "t7-lunch",
    }
    form.update(overrides)
    return client.post("/expenses/add", data=form, follow_redirects=follow)


def count_expenses(uid=None):
    conn = db.get_db()
    try:
        if uid is None:
            return conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
        return conn.execute(
            "SELECT COUNT(*) FROM expenses WHERE user_id = ?", (uid,)
        ).fetchone()[0]
    finally:
        conn.close()


def last_expense(uid):
    conn = db.get_db()
    try:
        return conn.execute(
            "SELECT * FROM expenses WHERE user_id = ? ORDER BY id DESC LIMIT 1",
            (uid,),
        ).fetchone()
    finally:
        conn.close()


def validate(*args):
    from app import validate_expense

    return validate_expense(*args)


# ---------- Access ----------


def test_get_signed_out_redirects_to_login(client):
    resp = client.get("/expenses/add")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_post_signed_out_redirects_and_inserts_nothing(client):
    before = count_expenses()
    resp = post(client)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")
    assert count_expenses() == before


# ---------- Form ----------


def test_form_renders_for_signed_in_user(client, user_id):
    resp = client.get("/expenses/add")
    assert resp.status_code == 200
    html = resp.data.decode()
    assert "Add an expense" in html
    assert 'name="amount"' in html
    assert 'name="description"' in html


def test_form_lists_all_seven_categories(client, user_id):
    html = client.get("/expenses/add").data.decode()
    for category in db.CATEGORIES:
        assert f'<option value="{category}"' in html
    assert len(re.findall(r'<option value="[^"]+"', html)) == 7


def test_form_date_defaults_to_today(client, user_id):
    html = client.get("/expenses/add").data.decode()
    assert f'value="{date.today().isoformat()}"' in html


def test_template_uses_url_for_and_no_hardcoded_urls():
    with open(TEMPLATE, encoding="utf-8") as f:
        source = f.read()
    assert "url_for('add_expense')" in source
    assert "url_for('profile')" in source
    assert 'action="/' not in source
    assert 'href="/' not in source


def test_no_inline_styles_or_hex_colours():
    with open(TEMPLATE, encoding="utf-8") as f:
        template = f.read()
    with open(CSS, encoding="utf-8") as f:
        css = f.read()
    assert "style=" not in template
    assert "<style" not in template
    assert not HEX_RE.search(css)


def test_profile_has_add_expense_button(client, user_id):
    html = client.get("/profile").data.decode()
    assert 'href="/expenses/add"' in html
    assert "Add expense" in html


# ---------- Saving ----------


def test_valid_post_redirects_to_profile(client, user_id):
    resp = post(client)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")


def test_valid_post_shows_flash_and_new_expense(client, user_id):
    html = post(client, follow=True).data.decode()
    assert "Expense added." in html
    assert "₹250.50" in html
    assert "t7-lunch" in html


def test_row_is_stored_for_session_user(client, user_id):
    post(client, amount="99.90", category="Bills", date="2025-03-04", description="x")
    row = last_expense(user_id)
    assert row["user_id"] == user_id
    assert row["amount"] == 99.90
    assert row["category"] == "Bills"
    assert row["date"] == "2025-03-04"
    assert row["description"] == "x"
    assert count_expenses(user_id) == 1


def test_forged_user_id_field_is_ignored(client, user_id):
    other = db.create_user("Other", "other@example.com", "password123")
    post(client, user_id=str(other))
    assert count_expenses(user_id) == 1
    assert count_expenses(other) == 0


def test_expense_counts_in_totals_and_breakdown(client, user_id):
    post(client, amount="300", category="Health")
    html = client.get("/profile").data.decode()
    assert "₹300.00" in html
    assert ">Health<" in html


def test_expense_respects_date_filter(client, user_id):
    post(client, date="2024-01-15", description="t7-january")
    inside = client.get(
        "/profile", query_string={"date_from": "2024-01-01", "date_to": "2024-01-31"}
    ).data.decode()
    outside = client.get(
        "/profile", query_string={"date_from": "2024-02-01", "date_to": "2024-02-29"}
    ).data.decode()
    assert "t7-january" in inside
    assert "t7-january" not in outside


@pytest.mark.parametrize("description", ["", "   "])
def test_blank_description_is_stored_as_null(client, user_id, description):
    html = post(client, follow=True, description=description).data.decode()
    assert last_expense(user_id)["description"] is None
    assert "No description" in html


@pytest.mark.parametrize(
    "overrides",
    [
        {"amount": "0.01"},
        {"amount": "10000000"},
        {"description": "d" * 200},
    ],
)
def test_boundary_values_are_accepted(client, user_id, overrides):
    resp = post(client, **overrides)
    assert resp.status_code == 302
    assert count_expenses(user_id) == 1


@pytest.mark.parametrize("raw, stored", [("12.345", 12.35), ("2.675", 2.68)])
def test_amount_is_rounded_half_up(client, user_id, raw, stored):
    post(client, amount=raw)
    assert last_expense(user_id)["amount"] == stored


def test_validate_expense_rounds_and_cleans():
    cleaned, error = validate("2.675", "Food", "2025-01-02", "")
    assert error is None
    assert cleaned == {
        "amount": 2.68,
        "category": "Food",
        "date": "2025-01-02",
        "description": None,
    }


# ---------- Validation ----------

AMOUNT_INVALID = "Please enter a valid amount."
AMOUNT_POSITIVE = "Amount must be greater than 0."
AMOUNT_MAX = "Amount must be 10,000,000 or less."
CATEGORY_INVALID = "Please choose a valid category."
DATE_INVALID = "Please enter a valid date."
DESCRIPTION_LONG = "Description must be 200 characters or fewer."


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"amount": "0"}, AMOUNT_POSITIVE),
        ({"amount": "-5"}, AMOUNT_POSITIVE),
        ({"amount": "0.004"}, AMOUNT_POSITIVE),
        ({"amount": "abc"}, AMOUNT_INVALID),
        ({"amount": ""}, AMOUNT_INVALID),
        ({"amount": "nan"}, AMOUNT_INVALID),
        ({"amount": "inf"}, AMOUNT_INVALID),
        ({"amount": "-inf"}, AMOUNT_INVALID),
        ({"amount": "10000000.01"}, AMOUNT_MAX),
        ({"category": "Groceries"}, CATEGORY_INVALID),
        ({"category": "food"}, CATEGORY_INVALID),
        ({"category": ""}, CATEGORY_INVALID),
        ({"date": ""}, DATE_INVALID),
        ({"date": "2024-13-01"}, DATE_INVALID),
        ({"date": "15/01/2024"}, DATE_INVALID),
        ({"date": "2024-02-30"}, DATE_INVALID),
        ({"date": "abc"}, DATE_INVALID),
        ({"description": "x" * 201}, DESCRIPTION_LONG),
    ],
)
def test_invalid_input_rerenders_with_error(client, user_id, overrides, message):
    resp = post(client, **overrides)
    html = resp.data.decode()
    assert resp.status_code == 400
    assert "auth-error" in html
    assert message in html
    assert count_expenses(user_id) == 0


def test_invalid_amount_keeps_other_values(client, user_id):
    html = post(client, amount="abc", category="Bills", date="2025-05-06").data.decode()
    assert 'value="t7-lunch"' in html
    assert 'value="2025-05-06"' in html
    assert re.search(r'<option value="Bills"\s+selected>', html)


def test_invalid_category_keeps_description_and_amount(client, user_id):
    html = post(client, category="Groceries").data.decode()
    assert 'value="250.50"' in html
    assert 'value="t7-lunch"' in html


# ---------- Isolation, refresh, cancel ----------


def test_other_user_never_sees_the_expense(client, user_id):
    post(client, description="t7-secret")
    client.get("/logout")
    new_user(client, "second@example.com")
    assert "t7-secret" not in client.get("/profile").data.decode()


def test_refreshing_profile_does_not_duplicate(client, user_id):
    post(client, follow=True)
    client.get("/profile")
    client.get("/profile")
    assert count_expenses(user_id) == 1


def test_cancel_links_to_profile_and_saves_nothing(client, user_id):
    html = client.get("/expenses/add").data.decode()
    assert re.search(
        r'<a href="/profile" class="btn-ghost form-cancel">Cancel</a>', html
    )
    client.get("/profile")
    assert count_expenses(user_id) == 0
