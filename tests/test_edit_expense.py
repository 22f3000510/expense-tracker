import os
import re
from datetime import date

import pytest

from database import db

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(BASE_DIR, "templates")
EDIT_TEMPLATE = os.path.join(TEMPLATES, "edit_expense.html")
ADD_TEMPLATE = os.path.join(TEMPLATES, "add_expense.html")
PARTIAL = os.path.join(TEMPLATES, "partials", "expense_fields.html")
PROFILE_CSS = os.path.join(BASE_DIR, "static", "css", "profile.css")
HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")

AMOUNT_INVALID = "Please enter a valid amount."
AMOUNT_POSITIVE = "Amount must be greater than 0."
AMOUNT_MAX = "Amount must be 10,000,000 or less."
CATEGORY_INVALID = "Please choose a valid category."
DATE_INVALID = "Please enter a valid date."
DESCRIPTION_LONG = "Description must be 200 characters or fewer."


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
    return new_user(client, "editor@example.com")


@pytest.fixture
def expense_id(user_id):
    return make_expense(user_id)


def new_user(client, email):
    uid = db.create_user("Editor User", email, "password123")
    client.post("/login", data={"email": email, "password": "password123"})
    return uid


def make_expense(
    uid, amount=250.5, category="Food", day="2024-03-10", description="t8-lunch"
):
    return db.create_expense(uid, amount, category, day, description)


def fetch(eid):
    conn = db.get_db()
    try:
        row = conn.execute("SELECT * FROM expenses WHERE id = ?", (eid,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def edit(client, eid, follow=False, **overrides):
    form = {
        "amount": "999",
        "category": "Health",
        "date": "2024-03-12",
        "description": "t8-new",
    }
    form.update(overrides)
    return client.post(f"/expenses/{eid}/edit", data=form, follow_redirects=follow)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ---------- Edit links on the profile ----------


def test_profile_rows_have_edit_links(client, user_id):
    first = make_expense(user_id, description="t8-first", day=date.today().isoformat())
    second = make_expense(
        user_id, description="t8-second", day=date.today().isoformat()
    )
    html = client.get("/profile").data.decode()
    assert f'href="/expenses/{first}/edit"' in html
    assert f'href="/expenses/{second}/edit"' in html
    assert 'aria-label="Edit t8-first"' in html
    assert 'colspan="5"' not in html


def test_empty_profile_table_spans_five_columns(client, user_id):
    html = client.get("/profile").data.decode()
    assert 'colspan="5"' in html


def test_analytics_has_no_edit_column(client, user_id):
    assert "col-actions" not in client.get("/analytics").data.decode()


# ---------- Access ----------


def test_get_signed_out_redirects_to_login(client):
    eid = make_expense(db.get_user_by_email("demo@spendly.com")["id"])
    resp = client.get(f"/expenses/{eid}/edit")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_post_signed_out_redirects_and_changes_nothing(client):
    eid = make_expense(db.get_user_by_email("demo@spendly.com")["id"])
    before = fetch(eid)
    resp = edit(client, eid)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")
    assert fetch(eid) == before


# ---------- Pre-filled form ----------


def test_form_is_prefilled_with_current_values(client, expense_id):
    resp = client.get(f"/expenses/{expense_id}/edit")
    html = resp.data.decode()
    assert resp.status_code == 200
    assert "Edit expense" in html
    assert "Save changes" in html
    assert f'action="/expenses/{expense_id}/edit"' in html
    assert 'value="250.50"' in html
    assert re.search(r'<option value="Food"\s+selected>', html)
    assert 'value="2024-03-10"' in html
    assert 'value="t8-lunch"' in html


def test_null_description_prefills_empty(client, user_id):
    eid = make_expense(user_id, description=None)
    html = client.get(f"/expenses/{eid}/edit").data.decode()
    field = re.search(r'<input type="text" id="description"[^>]*>', html).group(0)
    assert 'value=""' in field


# ---------- Saving ----------


def test_valid_edit_redirects_to_profile(client, expense_id):
    resp = edit(client, expense_id)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")


def test_valid_edit_updates_row_and_shows_flash(client, user_id, expense_id):
    html = edit(client, expense_id, follow=True).data.decode()
    assert "Expense updated." in html
    row = fetch(expense_id)
    assert row["amount"] == 999
    assert row["category"] == "Health"
    assert row["date"] == "2024-03-12"
    assert row["description"] == "t8-new"
    assert row["user_id"] == user_id


def test_profile_shows_new_values(client, user_id):
    eid = make_expense(user_id, day=date.today().isoformat())
    html = edit(client, eid, follow=True, date=date.today().isoformat()).data.decode()
    assert "t8-new" in html
    assert "₹999.00" in html
    assert ">Health<" in html
    assert "t8-lunch" not in html


def test_saving_without_changes_still_succeeds(client, expense_id):
    resp = edit(
        client,
        expense_id,
        amount="250.50",
        category="Food",
        date="2024-03-10",
        description="t8-lunch",
    )
    assert resp.status_code == 302
    assert fetch(expense_id)["amount"] == 250.5


def test_amount_is_rounded_half_up(client, expense_id):
    edit(client, expense_id, amount="12.345")
    assert fetch(expense_id)["amount"] == 12.35


def test_totals_and_breakdown_reflect_edit(client, user_id):
    eid = make_expense(user_id, amount=100, day=date.today().isoformat())
    edit(client, eid, amount="400", category="Bills", date=date.today().isoformat())
    html = client.get("/profile").data.decode()
    assert "₹400.00" in html
    assert ">Bills<" in html
    assert "₹100.00" not in html
    assert ">Food<" not in html


def test_date_filter_reflects_edited_date(client, user_id):
    eid = make_expense(user_id, day="2024-01-15", description="t8-moved")
    edit(client, eid, date="2024-03-10", description="t8-moved")
    january = client.get(
        "/profile", query_string={"date_from": "2024-01-01", "date_to": "2024-01-31"}
    ).data.decode()
    march = client.get(
        "/profile", query_string={"date_from": "2024-03-01", "date_to": "2024-03-31"}
    ).data.decode()
    assert "t8-moved" not in january
    assert "t8-moved" in march


@pytest.mark.parametrize("description", ["", "   "])
def test_clearing_description_stores_null(client, user_id, description):
    eid = make_expense(user_id, day=date.today().isoformat())
    html = edit(
        client,
        eid,
        follow=True,
        description=description,
        date=date.today().isoformat(),
    ).data.decode()
    assert fetch(eid)["description"] is None
    assert "No description" in html


# ---------- Validation ----------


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
def test_invalid_input_rerenders_and_keeps_row(client, expense_id, overrides, message):
    before = fetch(expense_id)
    resp = edit(client, expense_id, **overrides)
    html = resp.data.decode()
    assert resp.status_code == 400
    assert "auth-error" in html
    assert message in html
    assert fetch(expense_id) == before


def test_invalid_input_keeps_entered_values(client, expense_id):
    html = edit(
        client, expense_id, amount="abc", category="Bills", date="2025-05-06"
    ).data.decode()
    assert 'value="t8-new"' in html
    assert 'value="2025-05-06"' in html
    assert re.search(r'<option value="Bills"\s+selected>', html)
    assert f'action="/expenses/{expense_id}/edit"' in html


# ---------- Not found / not yours ----------


def test_missing_expense_returns_404(client, user_id):
    assert client.get("/expenses/999999/edit").status_code == 404
    assert edit(client, 999999).status_code == 404


def test_other_users_expense_returns_404_and_is_unchanged(client, user_id):
    other = db.create_user("Other", "other@example.com", "password123")
    eid = make_expense(other, description="t8-theirs")
    before = fetch(eid)
    assert client.get(f"/expenses/{eid}/edit").status_code == 404
    assert edit(client, eid).status_code == 404
    assert fetch(eid) == before


def test_invalid_post_to_other_users_expense_is_404_not_400(client, user_id):
    other = db.create_user("Other", "other@example.com", "password123")
    eid = make_expense(other)
    assert edit(client, eid, amount="abc").status_code == 404


def test_forged_id_and_user_id_fields_are_ignored(client, user_id, expense_id):
    other = db.create_user("Other", "other@example.com", "password123")
    theirs = make_expense(other, description="t8-theirs")
    their_before = fetch(theirs)
    edit(client, expense_id, id=str(theirs), user_id=str(other))
    assert fetch(theirs) == their_before
    mine = fetch(expense_id)
    assert mine["description"] == "t8-new"
    assert mine["user_id"] == user_id


# ---------- Cancel and the shared form ----------


def test_cancel_links_to_profile_and_saves_nothing(client, expense_id):
    before = fetch(expense_id)
    html = client.get(f"/expenses/{expense_id}/edit").data.decode()
    assert '<a href="/profile" class="btn-ghost form-cancel">Cancel</a>' in html
    client.get("/profile")
    assert fetch(expense_id) == before


def test_add_form_still_renders_the_same_fields(client, user_id):
    html = client.get("/expenses/add").data.decode()
    assert "Add an expense" in html
    assert "Save expense" in html
    assert re.search(r'id="amount"[^>]*autofocus', html)
    assert len(re.findall(r'<option value="[^"]+"', html)) == 7
    assert f'value="{date.today().isoformat()}"' in html
    assert '{% include "partials/expense_fields.html" %}' in read(ADD_TEMPLATE)


# ---------- Template and CSS rules ----------


def test_templates_use_url_for_and_no_inline_styles():
    edit_source = read(EDIT_TEMPLATE)
    assert "url_for('edit_expense', id=expense_id)" in edit_source
    assert "url_for('profile')" in edit_source
    for source in (edit_source, read(PARTIAL)):
        assert 'action="/' not in source
        assert 'href="/' not in source
        assert "style=" not in source
        assert not HEX_RE.search(source)


def test_profile_css_has_no_hex_colours():
    assert not HEX_RE.search(read(PROFILE_CSS))
