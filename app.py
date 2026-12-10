import os
import re
import sqlite3
from datetime import date

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import create_user, get_db, get_user_by_email, init_db, seed_db

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-insecure-key")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DUPLICATE_EMAIL_ERROR = "An account with that email already exists."
INVALID_LOGIN_ERROR = "Invalid email or password."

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
        return render_template(
            "register.html", error=error, name=name, email=email
        ), 400

    duplicate = get_user_by_email(email) is not None
    if not duplicate:
        try:
            create_user(name, email, password)
        except sqlite3.IntegrityError:  # email taken between check and insert
            duplicate = True
    if duplicate:
        return render_template(
            "register.html", error=DUPLICATE_EMAIL_ERROR, name=name, email=email
        ), 409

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
        return render_template(
            "login.html", error=INVALID_LOGIN_ERROR, email=email
        ), 401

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


# Hardcoded profile data for Step 4. Step 5 replaces these with DB queries.
PROFILE_USER = {
    "name": "Demo User",
    "email": "demo@spendly.com",
    "member_since": date(2026, 9, 14),
}

PROFILE_STATS = {
    "total_spent": 4951.24,
    "transaction_count": 8,
    "top_category": "Shopping",
}

PROFILE_TRANSACTIONS = [
    {"date": date(2026, 12, 26), "description": "Miscellaneous", "category": "Other", "amount": 150.00},
    {"date": date(2026, 12, 20), "description": "Dinner with friends", "category": "Food", "amount": 320.75},
    {"date": date(2026, 12, 15), "description": "New shoes", "category": "Shopping", "amount": 1899.99},
    {"date": date(2026, 12, 12), "description": "Movie tickets", "category": "Entertainment", "amount": 600.00},
    {"date": date(2026, 12, 8), "description": "Pharmacy", "category": "Health", "amount": 450.00},
    {"date": date(2026, 12, 5), "description": "Metro card top-up", "category": "Transport", "amount": 80.00},
    {"date": date(2026, 12, 3), "description": "Groceries", "category": "Food", "amount": 250.50},
    {"date": date(2026, 12, 1), "description": "Electricity bill", "category": "Bills", "amount": 1200.00},
]

# Sorted largest first; percent is each category's share of total_spent.
PROFILE_CATEGORIES = [
    {"name": "Shopping", "amount": 1899.99, "percent": 38.4},
    {"name": "Bills", "amount": 1200.00, "percent": 24.2},
    {"name": "Entertainment", "amount": 600.00, "percent": 12.1},
    {"name": "Food", "amount": 571.25, "percent": 11.5},
    {"name": "Health", "amount": 450.00, "percent": 9.1},
    {"name": "Other", "amount": 150.00, "percent": 3.0},
    {"name": "Transport", "amount": 80.00, "percent": 1.6},
]


@app.route("/profile")
def profile():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    return render_template(
        "profile.html",
        user=PROFILE_USER,
        stats=PROFILE_STATS,
        transactions=PROFILE_TRANSACTIONS,
        categories=PROFILE_CATEGORIES,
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

@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
