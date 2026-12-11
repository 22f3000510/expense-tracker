import os
import re
from datetime import date

import pytest

from database import db

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(BASE_DIR, "templates")
DELETE_TEMPLATE = os.path.join(TEMPLATES, "delete_expense.html")
EDIT_TEMPLATE = os.path.join(TEMPLATES, "edit_expense.html")
PROFILE_TEMPLATE = os.path.join(TEMPLATES, "profile.html")
CSS_DIR = os.path.join(BASE_DIR, "static", "css")
ADD_CSS = os.path.join(CSS_DIR, "add_expense.css")
PROFILE_CSS = os.path.join(CSS_DIR, "profile.css")
STYLE_CSS = os.path.join(CSS_DIR, "style.css")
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
    return new_user(client, "deleter@example.com")


@pytest.fixture
def expense_id(user_id):
    return make_expense(user_id)


def new_user(client, email):
    uid = db.create_user("Deleter User", email, "password123")
    client.post("/login", data={"email": email, "password": "password123"})
    return uid


def make_expense(
    uid, amount=250.5, category="Food", day="2024-03-10", description="t9-lunch"
):
    return db.create_expense(uid, amount, category, day, description)


def fetch(eid):
    conn = db.get_db()
    try:
        row = conn.execute("SELECT * FROM expenses WHERE id = ?", (eid,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def delete(client, eid, follow=False):
    return client.post(f"/expenses/{eid}/delete", follow_redirects=follow)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


TODAY = date.today().isoformat()


# ---------- Links ----------


def test_profile_rows_have_delete_links(client, user_id):
    first = make_expense(user_id, day=TODAY, description="t9-first")
    second = make_expense(user_id, day=TODAY, description="t9-second")
    html = client.get("/profile").data.decode()
    assert f'href="/expenses/{first}/delete"' in html
    assert f'href="/expenses/{second}/delete"' in html
    assert 'aria-label="Delete t9-first"' in html
    assert 'class="tx-delete"' in html


def test_analytics_has_no_actions_column(client, user_id):
    make_expense(user_id, day=TODAY)
    html = client.get("/analytics").data.decode()
    assert "col-actions" not in html
    assert "tx-delete" not in html


def test_edit_page_links_to_delete_page(client, expense_id):
    html = client.get(f"/expenses/{expense_id}/edit").data.decode()
    assert f'href="/expenses/{expense_id}/delete"' in html
    assert "Delete this expense" in html


# ---------- Access ----------


def test_get_signed_out_redirects_to_login(client):
    eid = make_expense(db.get_user_by_email("demo@spendly.com")["id"])
    resp = client.get(f"/expenses/{eid}/delete")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_post_signed_out_redirects_and_deletes_nothing(client):
    eid = make_expense(db.get_user_by_email("demo@spendly.com")["id"])
    resp = delete(client, eid)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")
    assert fetch(eid) is not None


# ---------- Confirmation page ----------


def test_confirmation_page_shows_expense(client, expense_id):
    resp = client.get(f"/expenses/{expense_id}/delete")
    html = resp.data.decode()
    assert resp.status_code == 200
    assert "Delete this expense?" in html
    assert "This can&#39;t be undone." in html or "This can't be undone." in html
    assert "₹250.50" in html
    assert 'class="category-badge cat-food"' in html
    assert 'datetime="2024-03-10"' in html
    assert "10 Mar 2024" in html
    assert "t9-lunch" in html
    assert 'method="post"' in html
    assert f'action="/expenses/{expense_id}/delete"' in html
    assert "Delete expense" in html


def test_confirmation_amount_uses_thousands_separator(client, user_id):
    eid = make_expense(user_id, amount=1234.5)
    assert "₹1,234.50" in client.get(f"/expenses/{eid}/delete").data.decode()


def test_null_description_shows_placeholder(client, user_id):
    eid = make_expense(user_id, description="")
    assert "No description" in client.get(f"/expenses/{eid}/delete").data.decode()


def test_get_does_not_delete(client, expense_id):
    client.get(f"/expenses/{expense_id}/delete")
    client.get(f"/expenses/{expense_id}/delete")
    assert fetch(expense_id) is not None


# ---------- Deleting ----------


def test_post_redirects_to_profile(client, expense_id):
    resp = delete(client, expense_id)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")


def test_post_deletes_row_and_flashes(client, user_id):
    eid = make_expense(user_id, day=TODAY)
    html = delete(client, eid, follow=True).data.decode()
    assert fetch(eid) is None
    assert "Expense deleted." in html
    assert "t9-lunch" not in html


def test_totals_and_breakdown_exclude_deleted(client, user_id):
    make_expense(user_id, amount=100, category="Food", day=TODAY, description="keep")
    gone = make_expense(
        user_id, amount=50, category="Health", day=TODAY, description="gone"
    )
    delete(client, gone)
    html = client.get("/profile").data.decode()
    assert "₹100.00" in html
    assert "₹150.00" not in html
    assert "cat-health" not in html


def test_date_filter_excludes_deleted(client, user_id):
    eid = make_expense(user_id, day="2024-03-10", description="t9-march")
    delete(client, eid)
    html = client.get(
        "/profile", query_string={"date_from": "2024-03-01", "date_to": "2024-03-31"}
    ).data.decode()
    assert "t9-march" not in html


def test_analytics_excludes_deleted(client, user_id):
    eid = make_expense(user_id, amount=777, day=TODAY)
    assert "₹777" in client.get("/analytics").data.decode()
    delete(client, eid)
    assert "₹777" not in client.get("/analytics").data.decode()


def test_cancel_links_to_edit_and_deletes_nothing(client, expense_id):
    html = client.get(f"/expenses/{expense_id}/delete").data.decode()
    assert (
        f'<a href="/expenses/{expense_id}/edit" class="btn-ghost form-cancel">Cancel</a>'
        in html
    )
    assert client.get(f"/expenses/{expense_id}/edit").status_code == 200
    assert fetch(expense_id) is not None


# ---------- Not found / not yours ----------


def test_missing_expense_get_and_post_404(client, user_id):
    assert client.get("/expenses/999999/delete").status_code == 404
    assert delete(client, 999999).status_code == 404


def test_other_users_expense_get_and_post_404_and_kept(client, user_id):
    other = db.create_user("Other", "other@example.com", "password123")
    eid = make_expense(other, description="t9-theirs")
    assert client.get(f"/expenses/{eid}/delete").status_code == 404
    assert delete(client, eid).status_code == 404
    assert fetch(eid) is not None


def test_post_already_deleted_returns_404(client, expense_id):
    delete(client, expense_id)
    assert delete(client, expense_id).status_code == 404


def test_deleting_one_leaves_others(client, user_id):
    target = make_expense(user_id, description="t9-target")
    mine = make_expense(user_id, description="t9-mine")
    other = db.create_user("Other", "other@example.com", "password123")
    theirs = make_expense(other, description="t9-theirs")
    before = (fetch(mine), fetch(theirs))
    delete(client, target)
    assert fetch(target) is None
    assert (fetch(mine), fetch(theirs)) == before


def test_remove_expense_helper(client, user_id):
    other = db.create_user("Other", "other@example.com", "password123")
    eid = make_expense(user_id)
    assert db.remove_expense(other, eid) is False
    assert fetch(eid) is not None
    assert db.remove_expense(user_id, eid) is True
    assert db.remove_expense(user_id, eid) is False


# ---------- Templates and CSS ----------


def test_delete_template_rules():
    source = read(DELETE_TEMPLATE)
    assert '{% extends "base.html" %}' in source
    assert "url_for('delete_expense', id=expense.id)" in source
    assert "url_for('edit_expense', id=expense.id)" in source
    for forbidden in ('href="/', 'action="/', "style=", "<style", "confirm("):
        assert forbidden not in source
    assert not HEX_RE.search(source)


def test_edit_and_profile_templates_link_with_url_for():
    assert "url_for('delete_expense', id=expense_id)" in read(EDIT_TEMPLATE)
    assert "url_for('delete_expense', id=tx.id)" in read(PROFILE_TEMPLATE)


def test_css_has_no_hex_colours():
    assert not HEX_RE.search(read(ADD_CSS))
    assert not HEX_RE.search(read(PROFILE_CSS))


def test_badge_rules_are_shared_in_style_css():
    style, profile = read(STYLE_CSS), read(PROFILE_CSS)
    assert ".category-badge {" in style
    assert ".cat-food" in style
    assert ".category-badge {" not in profile
    assert ".cat-food " not in profile


def test_profile_and_analytics_still_render_badges(client, user_id):
    make_expense(user_id, day=TODAY)
    assert "category-badge cat-food" in client.get("/profile").data.decode()
    analytics = client.get("/analytics").data.decode()
    assert "cat-food" in analytics


def test_mobile_action_rules_present():
    css = read(PROFILE_CSS)
    assert ".col-actions a + a" in css
    assert ".tx-delete" in css
