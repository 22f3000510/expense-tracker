"""Tests for Step 6: date-range filter on GET /profile.

Written from .claude/specs/06-date-filter-profile.md. Query helpers live in
database/db.py (approved deviation from the spec's database/queries.py).
"""

import calendar
import html as html_lib
import importlib
import re
from datetime import date, timedelta

import pytest

from database import db

ERROR_MSG = "Start date must be before end date."


# ---------------------------------------------------------------- fixtures --


@pytest.fixture
def app_module(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()
    db.seed_db()  # demo@spendly.com / demo123, 8 expenses, INR 4,951.24
    module = importlib.import_module("app")
    module.app.config.update(TESTING=True)
    return module


@pytest.fixture
def app(app_module):
    return app_module.app


@pytest.fixture
def client(app):
    return app.test_client()


def add_expense(user_id, amount, category, day, description):
    conn = db.get_db()
    try:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, day, description),
        )
        conn.commit()
    finally:
        conn.close()


def login(client, email, password):
    client.post("/login", data={"email": email, "password": password})
    return client


@pytest.fixture
def demo_client(client):
    return login(client, "demo@spendly.com", "demo123")


@pytest.fixture
def fixed_user(client):
    """Fresh user with four expenses on fixed past dates (no clash with seed)."""
    uid = db.create_user("Fixed User", "fixed@example.com", "pw12345678")
    add_expense(uid, 100.00, "Food", "2024-01-10", "fx-jan-lunch")
    add_expense(uid, 200.00, "Transport", "2024-02-15", "fx-feb-cab")
    add_expense(uid, 300.00, "Food", "2024-03-20", "fx-mar-dinner")
    add_expense(uid, 400.00, "Shopping", "2024-04-25", "fx-apr-shoes")
    login(client, "fixed@example.com", "pw12345678")
    return uid


@pytest.fixture
def preset_user(client, app_module):
    """Fresh user with expenses placed around each preset boundary."""
    today = date.today()
    month_start = today.replace(day=1)
    month_end = today.replace(day=calendar.monthrange(today.year, today.month)[1])
    three = app_module.months_ago(today, 3)
    six = app_module.months_ago(today, 6)
    uid = db.create_user("Preset User", "preset@example.com", "pw12345678")
    rows = [
        ("pz-today", today),
        ("pz-month-start", month_start),
        ("pz-month-end", month_end),
        ("pz-edge-3m", three),
        ("pz-before-3m", three - timedelta(days=1)),
        ("pz-edge-6m", six),
        ("pz-before-6m", six - timedelta(days=1)),
        ("pz-ancient", date(2000, 1, 1)),
    ]
    for desc, day in rows:
        add_expense(uid, 10.00, "Food", day.isoformat(), desc)
    login(client, "preset@example.com", "pw12345678")
    return uid


@pytest.fixture
def empty_user(client):
    db.create_user("Empty User", "empty@example.com", "pw12345678")
    return login(client, "empty@example.com", "pw12345678")


# ----------------------------------------------------------------- helpers --


def get_page(client, **params):
    resp = client.get("/profile", query_string=params)
    assert resp.status_code == 200, f"expected 200, got {resp.status_code}"
    return resp.data.decode()


def stat_values(page):
    return re.findall(r'class="profile-stat-value">([^<]*)<', page)


def tbody(page):
    return page.split("<tbody>")[1].split("</tbody>")[0]


def legend_names(page):
    return re.findall(r'class="legend-name">([^<]*)<', page)


def preset_links(page):
    """Return list of (classes, href, label) for a.filter-preset anchors."""
    found = re.findall(
        r'<a\s+class="(filter-preset[^"]*)"[^>]*?href="([^"]*)"[^>]*>([^<]*)</a>',
        page,
        re.S,
    )
    return [(c, html_lib.unescape(h), l.strip()) for c, h, l in found]


def active_labels(page):
    return [l for c, _, l in preset_links(page) if "is-active" in c.split()]


def custom_form_tag(page):
    match = re.search(r'<form[^>]*class="filter-custom[^"]*"[^>]*>', page)
    assert match, "custom range form.filter-custom not found"
    return match.group(0)


# ------------------------------------------------------------- auth guard --


class TestAuthGuard:
    @pytest.mark.parametrize(
        "query",
        [
            {},
            {"date_from": "2024-01-01", "date_to": "2024-12-31"},
            {"date_from": "bad", "date_to": "worse"},
        ],
    )
    def test_profile_signed_out_redirects_to_login(self, client, query):
        resp = client.get("/profile", query_string=query)
        assert resp.status_code == 302, "signed-out request must redirect"
        assert resp.headers["Location"].endswith("/login")


# ------------------------------------------------------- no params = all --


class TestUnfiltered:
    def test_no_params_shows_all_expenses_like_step5(self, demo_client):
        page = get_page(demo_client)
        values = stat_values(page)
        assert values[0] == "₹4,951.24", "all-time total expected"
        assert values[1] == "8", "all 8 seed transactions expected"

    def test_no_params_marks_all_time_preset_active(self, demo_client):
        page = get_page(demo_client)
        assert active_labels(page) == ["All Time"]

    def test_no_params_does_not_flash_error(self, demo_client):
        assert ERROR_MSG not in get_page(demo_client)

    def test_no_params_custom_form_not_active(self, demo_client):
        assert "is-active" not in custom_form_tag(get_page(demo_client))

    def test_only_date_from_falls_back_to_unfiltered(self, fixed_user, client):
        page = get_page(client, date_from="2024-03-01")
        assert stat_values(page)[1] == "4", "one bound only means no filter"

    def test_only_date_to_falls_back_to_unfiltered(self, fixed_user, client):
        page = get_page(client, date_to="2024-01-31")
        assert stat_values(page)[1] == "4", "one bound only means no filter"


# ---------------------------------------------------------- custom range --


class TestCustomRange:
    RANGE = {"date_from": "2024-02-01", "date_to": "2024-03-31"}

    def test_custom_range_filters_summary_stats(self, fixed_user, client):
        values = stat_values(get_page(client, **self.RANGE))
        assert values[0] == "₹500.00"
        assert values[1] == "2"
        assert values[2] == "Food", "top category within range"

    def test_custom_range_filters_transactions(self, fixed_user, client):
        body = tbody(get_page(client, **self.RANGE))
        assert "fx-feb-cab" in body and "fx-mar-dinner" in body
        assert "fx-jan-lunch" not in body
        assert "fx-apr-shoes" not in body

    def test_custom_range_filters_category_breakdown(self, fixed_user, client):
        page = get_page(client, **self.RANGE)
        assert sorted(legend_names(page)) == ["Food", "Transport"]
        assert "60.0%" in page and "40.0%" in page, "percentages recalculated"

    def test_custom_range_bounds_are_inclusive(self, fixed_user, client):
        page = get_page(client, date_from="2024-01-10", date_to="2024-04-25")
        assert stat_values(page)[1] == "4", "both boundary days included"
        assert stat_values(page)[0] == "₹1,000.00"

    def test_single_day_range(self, fixed_user, client):
        page = get_page(client, date_from="2024-02-15", date_to="2024-02-15")
        assert stat_values(page)[1] == "1"
        assert "fx-feb-cab" in tbody(page)

    def test_custom_range_marks_custom_form_active(self, fixed_user, client):
        page = get_page(client, **self.RANGE)
        assert "is-active" in custom_form_tag(page)
        assert active_labels(page) == [], "no preset active for custom range"

    def test_custom_range_values_reflected_in_date_inputs(self, fixed_user, client):
        page = get_page(client, **self.RANGE)
        assert 'name="date_from"' in page and 'value="2024-02-01"' in page
        assert 'name="date_to"' in page and 'value="2024-03-31"' in page

    def test_custom_form_has_two_date_inputs_and_apply(self, demo_client):
        page = get_page(demo_client)
        assert len(re.findall(r'<input[^>]*type="date"', page)) == 2
        assert re.search(r'name="date_from"', page)
        assert re.search(r'name="date_to"', page)
        assert "Apply" in page

    def test_custom_form_submits_via_get_to_profile(self, demo_client):
        tag = custom_form_tag(get_page(demo_client))
        assert 'method="get"' in tag.lower()
        assert "/profile" in tag

    def test_amounts_keep_rupee_symbol_when_filtered(self, fixed_user, client):
        page = get_page(client, **self.RANGE)
        assert "₹500.00" in page
        assert "₹200.00" in tbody(page) and "₹300.00" in tbody(page)

    def test_range_with_no_expenses_shows_zero_state(self, fixed_user, client):
        page = get_page(client, date_from="1999-01-01", date_to="1999-12-31")
        values = stat_values(page)
        assert values[0] == "₹0.00"
        assert values[1] == "0"
        assert legend_names(page) == [], "empty category breakdown"
        assert "<td" in tbody(page) and "fx-" not in tbody(page)

    def test_user_with_no_expenses_at_all_no_errors(self, empty_user):
        page = get_page(empty_user, date_from="2024-01-01", date_to="2024-12-31")
        assert stat_values(page)[0] == "₹0.00"
        assert stat_values(page)[1] == "0"
        assert legend_names(page) == []

    def test_user_with_no_expenses_unfiltered_no_errors(self, empty_user):
        page = get_page(empty_user)
        assert stat_values(page)[:2] == ["₹0.00", "0"]


# ------------------------------------------------------------- validation --


class TestValidation:
    def test_reversed_range_flashes_error(self, fixed_user, client):
        page = get_page(client, date_from="2024-03-31", date_to="2024-02-01")
        assert ERROR_MSG in page

    def test_reversed_range_falls_back_to_unfiltered(self, fixed_user, client):
        page = get_page(client, date_from="2024-03-31", date_to="2024-02-01")
        assert stat_values(page)[:2] == ["₹1,000.00", "4"]
        assert "fx-jan-lunch" in tbody(page) and "fx-apr-shoes" in tbody(page)

    def test_reversed_range_does_not_mark_custom_active(self, fixed_user, client):
        page = get_page(client, date_from="2024-03-31", date_to="2024-02-01")
        assert "is-active" not in custom_form_tag(page)

    @pytest.mark.parametrize(
        "params",
        [
            {"date_from": "not-a-date", "date_to": "2024-03-31"},
            {"date_from": "2024-01-01", "date_to": "not-a-date"},
            {"date_from": "not-a-date", "date_to": "also-bad"},
            {"date_from": "", "date_to": ""},
            {"date_from": "2024-02-30", "date_to": "2024-03-31"},
            {"date_from": "2024-13-01", "date_to": "2024-14-01"},
            {"date_from": "01/02/2024", "date_to": "31/03/2024"},
            {"date_from": "2024-1-1", "date_to": "2024-12-31x"},
            {"date_from": "x" * 5000, "date_to": "y" * 5000},
        ],
    )
    def test_malformed_dates_fall_back_silently(self, fixed_user, client, params):
        resp = client.get("/profile", query_string=params)
        assert resp.status_code == 200, "malformed dates must not crash"
        page = resp.data.decode()
        assert stat_values(page)[:2] == ["₹1,000.00", "4"], "unfiltered view"
        assert ERROR_MSG not in page, "malformed input is silent, no flash"

    @pytest.mark.parametrize(
        "payload",
        [
            "2024-01-01' OR '1'='1",
            "'; DROP TABLE expenses; --",
            '2024-01-01" OR 1=1 --',
        ],
    )
    def test_sql_injection_in_dates_is_harmless(self, fixed_user, client, payload):
        resp = client.get(
            "/profile", query_string={"date_from": payload, "date_to": payload}
        )
        assert resp.status_code == 200
        assert stat_values(resp.data.decode())[1] == "4"
        conn = db.get_db()
        try:
            count = conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
        finally:
            conn.close()
        assert count >= 4, "expenses table must be intact"

    def test_valid_range_does_not_flash_error(self, fixed_user, client):
        page = get_page(client, date_from="2024-01-01", date_to="2024-12-31")
        assert ERROR_MSG not in page

    def test_flash_error_shown_only_once(self, fixed_user, client):
        get_page(client, date_from="2024-03-31", date_to="2024-02-01")
        assert ERROR_MSG not in get_page(client), "flash consumed after display"


# ---------------------------------------------------------------- presets --


class TestPresets:
    def test_four_presets_in_order(self, demo_client):
        labels = [l for _, _, l in preset_links(get_page(demo_client))]
        assert labels == ["This Month", "Last 3 Months", "Last 6 Months", "All Time"]

    def test_all_time_link_is_clean_profile_url(self, demo_client):
        links = {l: h for _, h, l in preset_links(get_page(demo_client))}
        href = links["All Time"]
        assert "?" not in href and "date_from" not in href
        assert href.endswith("/profile")

    def test_this_month_link_spans_first_to_last_day(self, demo_client):
        today = date.today()
        last = calendar.monthrange(today.year, today.month)[1]
        href = {l: h for _, h, l in preset_links(get_page(demo_client))}["This Month"]
        assert f"date_from={today.replace(day=1).isoformat()}" in href
        assert f"date_to={today.replace(day=last).isoformat()}" in href

    @pytest.mark.parametrize(
        "label,months", [("Last 3 Months", 3), ("Last 6 Months", 6)]
    )
    def test_last_n_months_link_ends_today(
        self, demo_client, app_module, label, months
    ):
        today = date.today()
        href = {l: h for _, h, l in preset_links(get_page(demo_client))}[label]
        assert f"date_from={app_module.months_ago(today, months).isoformat()}" in href
        assert f"date_to={today.isoformat()}" in href

    @pytest.mark.parametrize(
        "label,must_have,must_not_have",
        [
            (
                "This Month",
                {"pz-today", "pz-month-start", "pz-month-end"},
                {
                    "pz-edge-3m",
                    "pz-before-3m",
                    "pz-edge-6m",
                    "pz-before-6m",
                    "pz-ancient",
                },
            ),
            (
                "Last 3 Months",
                {"pz-today", "pz-month-start", "pz-edge-3m"},
                {"pz-before-3m", "pz-before-6m", "pz-ancient"},
            ),
            (
                "Last 6 Months",
                {
                    "pz-today",
                    "pz-month-start",
                    "pz-edge-3m",
                    "pz-before-3m",
                    "pz-edge-6m",
                },
                {"pz-before-6m", "pz-ancient"},
            ),
            (
                "All Time",
                {
                    "pz-today",
                    "pz-edge-3m",
                    "pz-before-3m",
                    "pz-edge-6m",
                    "pz-before-6m",
                    "pz-ancient",
                    "pz-month-start",
                    "pz-month-end",
                },
                set(),
            ),
        ],
    )
    def test_following_preset_link_filters_transactions(
        self, preset_user, client, label, must_have, must_not_have
    ):
        home = get_page(client)
        href = {l: h for _, h, l in preset_links(home)}[label]
        resp = client.get(href)
        assert resp.status_code == 200
        body = tbody(resp.data.decode())
        for desc in must_have:
            assert desc in body, f"{desc} expected under '{label}'"
        for desc in must_not_have:
            assert desc not in body, f"{desc} must be excluded under '{label}'"

    @pytest.mark.parametrize(
        "label", ["This Month", "Last 3 Months", "Last 6 Months", "All Time"]
    )
    def test_active_preset_highlighted_after_click(self, preset_user, client, label):
        href = {l: h for _, h, l in preset_links(get_page(client))}[label]
        page = client.get(href).data.decode()
        assert active_labels(page) == [label], "only the clicked preset is active"
        assert "is-active" not in custom_form_tag(page)

    def test_preset_filters_all_three_sections(self, preset_user, client):
        href = {l: h for _, h, l in preset_links(get_page(client))}["This Month"]
        page = client.get(href).data.decode()
        count = int(stat_values(page)[1])
        assert count == 3, "exactly the three current-month expenses"
        assert "pz-ancient" not in tbody(page)
        assert stat_values(page)[0].startswith("₹")
        assert legend_names(page) == ["Food"]

    def test_this_month_total_matches_count_times_amount(self, preset_user, client):
        href = {l: h for _, h, l in preset_links(get_page(client))}["This Month"]
        page = client.get(href).data.decode()
        count = int(stat_values(page)[1])
        expected = f"₹{count * 10:,.2f}"
        assert stat_values(page)[0] == expected

    def test_preset_dates_computed_server_side_not_hardcoded(self, demo_client):
        """Links must be generated with url_for, i.e. be real /profile URLs."""
        for _, href, label in preset_links(get_page(demo_client)):
            assert href.startswith("/profile"), f"{label} link must target /profile"


# ----------------------------------------------------------- months_ago --


class TestMonthsAgo:
    @pytest.mark.parametrize(
        "today,months,expected",
        [
            (date(2024, 5, 15), 3, date(2024, 2, 15)),
            (date(2024, 5, 31), 3, date(2024, 2, 29)),  # clamped, leap year
            (date(2025, 5, 31), 3, date(2025, 2, 28)),  # clamped, non-leap
            (date(2024, 8, 31), 6, date(2024, 2, 29)),
            (date(2024, 2, 10), 3, date(2023, 11, 10)),  # crosses year boundary
            (date(2024, 1, 31), 6, date(2023, 7, 31)),
            (date(2024, 3, 31), 1, date(2024, 2, 29)),
        ],
    )
    def test_months_ago_clamps_to_month_length(
        self, app_module, today, months, expected
    ):
        assert app_module.months_ago(today, months) == expected


# ------------------------------------------------------- data isolation --


class TestDataIsolation:
    def test_filter_only_counts_current_users_expenses(self, fixed_user, client):
        other = db.create_user("Other", "other@example.com", "pw12345678")
        add_expense(other, 9999.00, "Bills", "2024-02-20", "other-secret")
        page = get_page(client, date_from="2024-02-01", date_to="2024-03-31")
        assert stat_values(page)[:2] == ["₹500.00", "2"]
        assert "other-secret" not in page

    def test_demo_user_unaffected_by_other_users_data(self, demo_client):
        other = db.create_user("Other", "other2@example.com", "pw12345678")
        add_expense(other, 1.00, "Food", date.today().isoformat(), "other-note")
        page = get_page(demo_client)
        assert stat_values(page)[:2] == ["₹4,951.24", "8"]
        assert "other-note" not in page

    def test_filtering_does_not_modify_database(self, fixed_user, client):
        def total_rows():
            conn = db.get_db()
            try:
                return conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
            finally:
                conn.close()

        before = total_rows()
        get_page(client, date_from="2024-01-01", date_to="2024-02-01")
        get_page(client, date_from="2024-03-01", date_to="2024-01-01")
        assert total_rows() == before


# --------------------------------------------------------- query helpers --


class TestQueryHelpers:
    @pytest.fixture
    def uid(self, app_module):
        user_id = db.create_user("Helper User", "helper@example.com", "pw12345678")
        add_expense(user_id, 100.00, "Food", "2024-01-10", "h-1")
        add_expense(user_id, 200.00, "Transport", "2024-02-15", "h-2")
        add_expense(user_id, 300.00, "Food", "2024-03-20", "h-3")
        add_expense(user_id, 400.00, "Shopping", "2024-04-25", "h-4")
        other = db.create_user("Helper Other", "helper2@example.com", "pw12345678")
        add_expense(other, 5000.00, "Food", "2024-02-20", "h-other")
        return user_id

    def test_get_summary_unfiltered(self, uid):
        total, count = db.get_summary(uid)
        assert (total, count) == (1000.00, 4)

    def test_get_summary_range(self, uid):
        total, count = db.get_summary(uid, "2024-02-01", "2024-03-31")
        assert (total, count) == (500.00, 2)

    def test_get_summary_inclusive_bounds(self, uid):
        assert db.get_summary(uid, "2024-02-15", "2024-02-15") == (200.00, 1)

    def test_get_summary_empty_range_returns_zero(self, uid):
        assert db.get_summary(uid, "1999-01-01", "1999-12-31") == (0, 0)

    def test_get_summary_isolated_per_user(self, uid):
        total, count = db.get_summary(uid, "2024-02-01", "2024-02-28")
        assert (total, count) == (200.00, 1), "other user's 5000 excluded"

    def test_get_summary_single_bound_is_unfiltered(self, uid):
        assert db.get_summary(uid, date_from="2024-03-01") == (1000.00, 4)

    def test_get_summary_injection_string_is_safe(self, uid):
        total, count = db.get_summary(uid, "x' OR '1'='1", "y' OR '1'='1")
        assert count == 0, "injection string compared as plain text"
        assert db.get_summary(uid)[1] == 4, "data untouched"

    def test_get_category_totals_between_range(self, uid):
        rows = db.get_category_totals_between(uid, "2024-02-01", "2024-03-31")
        got = {r["category"]: r["total"] for r in rows}
        assert got == {"Food": 300.00, "Transport": 200.00}

    def test_get_category_totals_between_unfiltered_matches_all(self, uid):
        rows = db.get_category_totals_between(uid)
        got = {r["category"]: r["total"] for r in rows}
        assert got == {"Food": 400.00, "Transport": 200.00, "Shopping": 400.00}

    def test_get_category_totals_between_empty_range(self, uid):
        assert (
            list(db.get_category_totals_between(uid, "1999-01-01", "1999-02-01")) == []
        )

    def test_get_category_totals_between_largest_first(self, uid):
        rows = db.get_category_totals_between(uid, "2024-01-01", "2024-03-31")
        totals = [r["total"] for r in rows]
        assert totals == sorted(totals, reverse=True)

    def test_get_recent_expenses_newest_first(self, uid):
        rows = db.get_recent_expenses(uid)
        assert [r["description"] for r in rows] == ["h-4", "h-3", "h-2", "h-1"]

    def test_get_recent_expenses_range(self, uid):
        rows = db.get_recent_expenses(uid, date_from="2024-02-01", date_to="2024-03-31")
        assert [r["description"] for r in rows] == ["h-3", "h-2"]

    def test_get_recent_expenses_limit_applies_within_range(self, uid):
        rows = db.get_recent_expenses(
            uid, limit=1, date_from="2024-01-01", date_to="2024-03-31"
        )
        assert [r["description"] for r in rows] == ["h-3"]

    def test_get_recent_expenses_default_limit_is_ten(self, uid):
        for i in range(12):
            add_expense(uid, 1.00, "Food", f"2023-06-{i + 1:02d}", f"bulk-{i}")
        assert len(db.get_recent_expenses(uid)) == 10

    def test_get_recent_expenses_excludes_other_users(self, uid):
        rows = db.get_recent_expenses(uid, date_from="2024-02-01", date_to="2024-02-28")
        assert [r["description"] for r in rows] == ["h-2"]

    def test_get_recent_expenses_empty_range(self, uid):
        assert (
            list(
                db.get_recent_expenses(
                    uid, date_from="1999-01-01", date_to="1999-02-01"
                )
            )
            == []
        )
