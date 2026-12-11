import calendar
import math
import os
import re
import sqlite3
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from database.db import (
    CATEGORIES,
    create_expense,
    create_user,
    get_category_totals,
    get_category_totals_between,
    get_daily_totals,
    get_expense,
    get_largest_expenses,
    get_month_summary,
    get_monthly_totals,
    get_recent_expenses,
    get_summary,
    get_user_by_email,
    get_user_by_id,
    init_db,
    remove_expense,
    seed_db,
    update_expense,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-insecure-key")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DUPLICATE_EMAIL_ERROR = "An account with that email already exists."
INVALID_LOGIN_ERROR = "Invalid email or password."
DATE_ORDER_ERROR = "Start date must be before end date."
MAX_AMOUNT = Decimal("10000000")
MAX_DESCRIPTION = 200
EXPENSE_FIELDS = ("amount", "category", "date", "description")

with app.app_context():
    init_db()
    seed_db()


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #


@app.route("/")
def landing():
    return render_template("landing.html")


def validate_registration(name, email, password):
    """Return an error message for invalid registration input, else None."""
    if not name:
        return "Please enter your name."
    if len(name) > 100:
        return "Name must be 100 characters or fewer."
    if not EMAIL_RE.match(email):
        return "Please enter a valid email address."
    if len(password) < 8:
        return "Password must be at least 8 characters."
    return None


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    # Re-render instead of abort(): the form must come back with the user's
    # name and email still filled in.
    error = validate_registration(name, email, password)
    if error:
        return (
            render_template("register.html", error=error, name=name, email=email),
            400,
        )

    duplicate = get_user_by_email(email) is not None
    if not duplicate:
        try:
            create_user(name, email, password)
        except sqlite3.IntegrityError:  # email taken between check and insert
            duplicate = True
    if duplicate:
        return (
            render_template(
                "register.html", error=DUPLICATE_EMAIL_ERROR, name=name, email=email
            ),
            409,
        )

    flash("Account created, please sign in.", "success")
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if "user_id" in session:
            return redirect(url_for("landing"))
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    # One generic error for unknown email and wrong password, so the form
    # does not reveal which emails are registered.
    user = get_user_by_email(email)
    if user is None or not check_password_hash(user["password_hash"], password):
        return (
            render_template("login.html", error=INVALID_LOGIN_ERROR, email=email),
            401,
        )

    # Clear first (prevents session fixation); flash() must come after,
    # because flashed messages live in the session.
    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    flash(f"Welcome back, {user['name']}.", "success")
    return redirect(url_for("landing"))


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("landing"))


def money(amount):
    return f"₹{amount:,.2f}"


def month_key(day):
    return day.strftime("%Y-%m")


def previous_month(day):
    return day.replace(day=1) - timedelta(days=1)


def parse_iso_date(value):
    """Return a date for a 'YYYY-MM-DD' string, or None if absent or malformed."""
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def months_ago(day, months):
    """Return the same day-of-month `months` earlier, clamped to that month's length."""
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def preset(key, label, date_from=None, date_to=None):
    """Return one filter preset; bounds are date objects, or None for All Time."""
    return {"key": key, "label": label, "date_from": date_from, "date_to": date_to}


def date_presets(today):
    """Return the profile filter presets, in display order."""
    month_end = today.replace(day=calendar.monthrange(today.year, today.month)[1])
    return [
        preset("this_month", "This Month", today.replace(day=1), month_end),
        preset("last_3", "Last 3 Months", months_ago(today, 3), today),
        preset("last_6", "Last 6 Months", months_ago(today, 6), today),
        preset("all", "All Time"),
    ]


def resolve_date_filter(args):
    """Return (date_from, date_to, error) from query args.

    Missing or malformed bounds mean no filter; a reversed range means no
    filter plus an error message for the user.
    """
    date_from = parse_iso_date(args.get("date_from"))
    date_to = parse_iso_date(args.get("date_to"))
    if date_from is None or date_to is None:
        return None, None, None
    if date_from > date_to:
        return None, None, DATE_ORDER_ERROR
    return date_from, date_to, None


def active_preset(presets, date_from, date_to):
    """Return the key of the preset matching the date range, or 'custom'."""
    for preset in presets:
        if (preset["date_from"], preset["date_to"]) == (date_from, date_to):
            return preset["key"]
    return "custom"


def range_label(date_from, date_to):
    """Return a human-readable label for the active date range."""
    # Build the day from .day: strftime's %-d (no zero padding) is not portable.
    if date_from is None:
        return "All time"
    return f"{date_from.day} {date_from:%b %Y} – {date_to.day} {date_to:%b %Y}"


def percent_change(current, previous):
    """Return the % change from previous to current, or None if previous is 0."""
    if not previous:
        return None
    return round((current - previous) / previous * 100)


def nice_ceiling(value):
    """Round value up to 1, 2, 2.5 or 5 times a power of ten (axis maximum)."""
    if value <= 0:
        return 100
    magnitude = 10 ** math.floor(math.log10(value))
    for step in (1, 2, 2.5, 5, 10):
        if value <= step * magnitude:
            return step * magnitude
    return 10 * magnitude


def axis_label(value):
    if value >= 1000:
        return f"₹{value / 1000:g}k"
    return f"₹{value:g}"


def expense_view(row):
    """Turn an expenses row into the dict the templates expect."""
    return {
        "id": row["id"],
        "date": date.fromisoformat(row["date"]),
        "description": row["description"] or "No description",
        "category": row["category"],
        "amount": row["amount"],
    }


def category_breakdown(rows, total):
    return [
        {
            "name": row["category"],
            "amount": row["total"],
            "count": row["count"],
            "percent": round(row["total"] / total * 100, 1) if total else 0,
        }
        for row in rows
    ]


def load_user(user_id):
    """Return the signed-in user as a dict, or None if the account is gone."""
    row = get_user_by_id(user_id)
    if row is None:
        return None
    return {
        "name": row["name"],
        "email": row["email"],
        "member_since": date.fromisoformat(row["created_at"][:10]),
    }


def iso_or_none(day):
    return day.isoformat() if day else None


def build_profile(user_id, user, today, date_from=None, date_to=None):
    # Dates stay date objects here; they become ISO strings only for SQL and HTML.
    start, end = iso_or_none(date_from), iso_or_none(date_to)
    total, count = get_summary(user_id, start, end)
    categories = category_breakdown(
        get_category_totals_between(user_id, start, end), total
    )
    presets = date_presets(today)
    active = active_preset(presets, date_from, date_to)
    return {
        "user": user,
        "stats": {
            "total_spent": total,
            "transaction_count": count,
            "top_category": categories[0]["name"] if categories else "None yet",
        },
        "transactions": [
            expense_view(r)
            for r in get_recent_expenses(user_id, date_from=start, date_to=end)
        ],
        "categories": categories,
        "presets": [
            {
                **p,
                "date_from": iso_or_none(p["date_from"]),
                "date_to": iso_or_none(p["date_to"]),
            }
            for p in presets
        ],
        "filter": {
            "date_from": start or "",
            "date_to": end or "",
            "active": active,
            "label": range_label(date_from, date_to),
        },
    }


# Chart geometry, in SVG viewBox units
CHART_WIDTH = 640
CHART_HEIGHT = 260
CHART_LEFT = 56
CHART_RIGHT = 12
CHART_TOP = 12
CHART_BOTTOM = 32


def chart_frame(max_value):
    """Return the axis maximum, a y-scaler and the four gridline ticks."""
    axis_max = nice_ceiling(max_value)
    plot_height = CHART_HEIGHT - CHART_TOP - CHART_BOTTOM

    def y_of(value):
        return CHART_TOP + plot_height * (1 - value / axis_max)

    ticks = [
        {"y": round(y_of(axis_max * i / 4), 1), "label": axis_label(axis_max * i / 4)}
        for i in range(5)
    ]
    return y_of, ticks


def cumulative_chart(user_id, today):
    """Running total of this month's spending, one point per day."""
    month_start = today.replace(day=1)
    days = calendar.monthrange(today.year, today.month)[1]
    by_day = {
        date.fromisoformat(r["date"]).day: r["total"]
        for r in get_daily_totals(user_id, month_key(today))
    }

    running, values = 0, []
    for day in range(1, days + 1):
        running += by_day.get(day, 0)
        values.append(running)

    y_of, ticks = chart_frame(values[-1])
    plot_width = CHART_WIDTH - CHART_LEFT - CHART_RIGHT
    step = plot_width / (days - 1)
    points = []
    for i, value in enumerate(values):
        day = month_start.replace(day=i + 1)
        points.append(
            {
                "x": round(CHART_LEFT + i * step, 1),
                "y": round(y_of(value), 1),
                "hit_x": round(CHART_LEFT + i * step - step / 2, 1),
                "label": day.strftime("%d %b").lstrip("0"),
                "tip": f"{money(value)} by {day.day} {day.strftime('%b')}"
                + (f" (+{money(by_day[i + 1])} that day)" if i + 1 in by_day else ""),
                "show_label": (i + 1) in (1, 8, 15, 22, days),
            }
        )
    return {
        "points": points,
        "line": " ".join(f"{p['x']},{p['y']}" for p in points),
        "area": f"{CHART_LEFT},{CHART_HEIGHT - CHART_BOTTOM} "
        + " ".join(f"{p['x']},{p['y']}" for p in points)
        + f" {points[-1]['x']},{CHART_HEIGHT - CHART_BOTTOM}",
        "hit_width": round(step, 1),
        "ticks": ticks,
    }


def monthly_chart(user_id, today):
    """One bar per month of the current year."""
    totals = {
        int(r["month"]): r["total"]
        for r in get_monthly_totals(user_id, str(today.year))
    }
    y_of, ticks = chart_frame(max(totals.values(), default=0))
    baseline = CHART_HEIGHT - CHART_BOTTOM
    slot = (CHART_WIDTH - CHART_LEFT - CHART_RIGHT) / 12
    bar_width = slot * 0.56
    bars = []
    for month in range(1, 13):
        value = totals.get(month, 0)
        x = CHART_LEFT + (month - 1) * slot + (slot - bar_width) / 2
        top = y_of(value)
        radius = min(4, baseline - top)
        # Rounded top corners only; the bar sits square on the baseline
        path = (
            (
                f"M{x:.1f},{baseline} V{top + radius:.1f} "
                f"Q{x:.1f},{top:.1f} {x + radius:.1f},{top:.1f} "
                f"H{x + bar_width - radius:.1f} "
                f"Q{x + bar_width:.1f},{top:.1f} {x + bar_width:.1f},{top + radius:.1f} "
                f"V{baseline} Z"
            )
            if value
            else None
        )
        name = calendar.month_abbr[month]
        bars.append(
            {
                "path": path,
                "hit_x": round(CHART_LEFT + (month - 1) * slot, 1),
                "label_x": round(x + bar_width / 2, 1),
                "label": name,
                "tip": f"{calendar.month_name[month]}: {money(value)}",
                "current": month == today.month,
            }
        )
    return {"bars": bars, "slot": round(slot, 1), "ticks": ticks}


def build_analytics(user_id, user, today):
    this_month, last_month = month_key(today), month_key(previous_month(today))
    total, count = get_month_summary(user_id, this_month)
    prev_total, prev_count = get_month_summary(user_id, last_month)
    average = total / count if count else 0
    prev_average = prev_total / prev_count if prev_count else 0

    prev_by_category = {
        r["category"]: r["total"] for r in get_category_totals(user_id, last_month)
    }
    categories = category_breakdown(get_category_totals(user_id, this_month), total)
    for cat in categories:
        cat["change"] = percent_change(
            cat["amount"], prev_by_category.get(cat["name"], 0)
        )

    return {
        "user": user,
        "month_name": today.strftime("%B %Y"),
        "prev_month_name": previous_month(today).strftime("%B %Y"),
        "stats": [
            {
                "label": "Spent this month",
                "value": money(total),
                "change": percent_change(total, prev_total),
            },
            {
                "label": "Transactions",
                "value": str(count),
                "change": percent_change(count, prev_count),
            },
            {
                "label": "Average per transaction",
                "value": money(average),
                "change": percent_change(average, prev_average),
            },
        ],
        "cumulative": cumulative_chart(user_id, today),
        "largest": [expense_view(r) for r in get_largest_expenses(user_id, this_month)],
        "categories": categories,
        "monthly": monthly_chart(user_id, today),
        "year": today.year,
        "chart": {
            "width": CHART_WIDTH,
            "height": CHART_HEIGHT,
            "left": CHART_LEFT,
            "right": CHART_WIDTH - CHART_RIGHT,
            "baseline": CHART_HEIGHT - CHART_BOTTOM,
        },
    }


def signed_in_user():
    """Return (user_id, user) for the session, or (None, None) if signed out."""
    user_id = session.get("user_id")
    user = load_user(user_id) if user_id else None
    if user is None:
        session.pop("user_id", None)
        session.pop("user_name", None)
        return None, None
    return user_id, user


def validate_expense(amount, category, expense_date, description):
    """Return (cleaned_values, None) for valid expense input, else (None, error).

    Inputs are stripped strings from the form. The amount is rounded half-up
    to 2 decimal places with Decimal, since float round() gets cases like
    2.675 wrong.
    """
    try:
        value = Decimal(amount)
    except InvalidOperation:
        return None, "Please enter a valid amount."
    if not value.is_finite():
        return None, "Please enter a valid amount."
    value = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if value <= 0:
        return None, "Amount must be greater than 0."
    if value > MAX_AMOUNT:
        return None, "Amount must be 10,000,000 or less."
    if category not in CATEGORIES:
        return None, "Please choose a valid category."
    parsed_date = parse_iso_date(expense_date)
    if parsed_date is None:
        return None, "Please enter a valid date."
    if len(description) > MAX_DESCRIPTION:
        return None, f"Description must be {MAX_DESCRIPTION} characters or fewer."
    return {
        "amount": float(value),
        "category": category,
        "date": parsed_date.isoformat(),
        "description": description or None,
    }, None


def expense_form(template, values, error=None, **extra):
    """Render an expense form (add or edit) with the given field values."""
    return render_template(
        template, categories=CATEGORIES, values=values, error=error, **extra
    )


def submitted_expense_values():
    """Return the expense fields from the posted form, stripped.

    Only EXPENSE_FIELDS are read: id and user_id never come from the form.
    """
    return {field: request.form.get(field, "").strip() for field in EXPENSE_FIELDS}


def expense_form_values(row):
    """Turn a stored expense row into the edit form's string values."""
    return {
        "amount": f"{row['amount']:.2f}",
        "category": row["category"],
        "date": row["date"],
        "description": row["description"] or "",
    }


@app.route("/profile")
def profile():
    user_id, user = signed_in_user()
    if user is None:
        return redirect(url_for("login"))
    date_from, date_to, error = resolve_date_filter(request.args)
    if error:
        flash(error, "error")
    return render_template(
        "profile.html",
        **build_profile(
            user_id, user, date.today(), date_from=date_from, date_to=date_to
        ),
    )


@app.route("/analytics")
def analytics():
    user_id, user = signed_in_user()
    if user is None:
        return redirect(url_for("login"))
    return render_template(
        "analytics.html", **build_analytics(user_id, user, date.today())
    )


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    user_id, user = signed_in_user()
    if user is None:
        return redirect(url_for("login"))
    if request.method == "GET":
        return expense_form(
            "add_expense.html",
            {
                "amount": "",
                "category": "",
                "date": date.today().isoformat(),
                "description": "",
            },
        )

    values = submitted_expense_values()
    cleaned, error = validate_expense(
        values["amount"], values["category"], values["date"], values["description"]
    )
    # Re-render instead of abort(): the form must come back with the input kept.
    if error:
        return expense_form("add_expense.html", values, error), 400

    # user_id comes from the session only; any user_id form field is ignored.
    create_expense(
        user_id,
        cleaned["amount"],
        cleaned["category"],
        cleaned["date"],
        cleaned["description"],
    )
    flash("Expense added.", "success")
    return redirect(url_for("profile"))


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    user_id, user = signed_in_user()
    if user is None:
        return redirect(url_for("login"))
    # Checked before validation: a missing expense and another user's expense
    # both get 404, so the response never reveals which ids exist.
    row = get_expense(user_id, id)
    if row is None:
        abort(404)
    if request.method == "GET":
        return expense_form(
            "edit_expense.html", expense_form_values(row), expense_id=id
        )

    values = submitted_expense_values()
    cleaned, error = validate_expense(
        values["amount"], values["category"], values["date"], values["description"]
    )
    if error:
        return expense_form("edit_expense.html", values, error, expense_id=id), 400

    updated = update_expense(
        user_id,
        id,
        cleaned["amount"],
        cleaned["category"],
        cleaned["date"],
        cleaned["description"],
    )
    if not updated:  # deleted between the check above and the update
        abort(404)
    flash("Expense updated.", "success")
    return redirect(url_for("profile"))


@app.route("/expenses/<int:id>/delete", methods=["GET", "POST"])
def delete_expense(id):
    user_id, user = signed_in_user()
    if user is None:
        return redirect(url_for("login"))
    # Same 404 for a missing expense and another user's, for both methods.
    row = get_expense(user_id, id)
    if row is None:
        abort(404)
    if request.method == "GET":  # confirmation page only; GET never deletes
        return render_template(
            "delete_expense.html",
            expense=expense_view(row),
            amount_label=money(row["amount"]),
        )
    if not remove_expense(user_id, id):  # vanished between the check and delete
        abort(404)
    flash("Expense deleted.", "success")
    return redirect(url_for("profile"))


if __name__ == "__main__":
    # Railway injects RAILWAY_ENVIRONMENT and PORT. There we listen on all
    # interfaces with the debugger off (it would allow remote code
    # execution); locally we keep the debugger on, bound to localhost:5001.
    on_railway = "RAILWAY_ENVIRONMENT" in os.environ
    app.run(
        host="0.0.0.0" if on_railway else "127.0.0.1",
        port=int(os.environ.get("PORT", 5001)),
        debug=not on_railway,
    )
