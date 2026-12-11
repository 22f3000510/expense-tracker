# Spec: Add Expense

## Overview
Step 7 replaces the `/expenses/add` stub with a working form so signed-in users
can record their own expenses. Until now, the only expenses in the app came from
`seed_db()`. The profile page, the date filter (Step 6) and analytics (Step 5)
all read from the `expenses` table, so this is the first step where users'
own data flows into them. The user enters an amount, a category (from the fixed
`CATEGORIES` list), a date (defaulting to today) and an optional description.
On success the expense is saved against the signed-in user, a success flash is
shown and the user lands on `/profile`, where the new expense appears. Invalid
input re-renders the form with an error message and the user's values kept.

## Depends on
- Step 1: Database setup (`expenses` table and the `CATEGORIES` tuple in `database/db.py`)
- Step 2: Registration (users exist)
- Step 3: Login and logout (`session["user_id"]` and the `signed_in_user()` helper)
- Steps 4–6: Profile page (redirect target, where the new expense shows up)

## Routes
- `GET /expenses/add` — render the add-expense form, with today's date prefilled — logged-in
- `POST /expenses/add` — validate the input, insert the expense, flash success and
  redirect to `/profile`; on invalid input, re-render the form with a 400 status — logged-in

The existing stub `@app.route("/expenses/add")` becomes
`methods=["GET", "POST"]`. Signed-out users are redirected to `/login` for both
methods. This follows the pattern `profile()` uses with `signed_in_user()`.

## Database changes
No database changes. The `expenses` table already has `user_id`, `amount` (REAL),
`category`, `date` (TEXT, `YYYY-MM-DD`), `description` (nullable) and
`created_at` columns.

New helper in `database/db.py`:
- `create_expense(user_id, amount, category, date, description)` inserts one row
  with a parameterized query and returns the new row id. An empty description is
  stored as `NULL`.

## Templates
- **Create:** `templates/add_expense.html`, which extends `base.html` and contains:
  - A form posting to `url_for('add_expense')` with these fields:
    - `amount`: `<input type="number" step="0.01" min="0.01">`, required
    - `category`: a `<select>` populated from `CATEGORIES`, required
    - `date`: `<input type="date">`, required, defaulting to today
    - `description`: a text input, optional, max 200 characters
  - An error message block shown when `error` is set
  - A "Save expense" submit button and a "Cancel" link to `url_for('profile')`
  - Submitted values re-filled after a validation error
- **Modify:** `templates/profile.html`: add an "Add expense" button (linking to
  `url_for('add_expense')`) next to the existing "View analytics" link

## Files to change
- `app.py`:
  - Turn the `add_expense()` stub into a GET/POST route.
  - Add `validate_expense(amount, category, expense_date, description)`, which returns
    `(cleaned_values, error)`.
  - Import `create_expense` and `CATEGORIES`.
- `database/db.py`: add `create_expense()`
- `templates/profile.html`: add the "Add expense" link
- `static/css/style.css` or a new page stylesheet: form layout if the existing
  `.form-group`, `.form-input` and `.btn-submit` styles don't cover a `<select>`
- `CLAUDE.md`: mark `GET/POST /expenses/add` as Implemented — Step 7 in the route table

## Files to create
- `templates/add_expense.html`
- `static/css/add_expense.css`, only if page-specific styles are needed (no inline `<style>`)

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs. Use raw `sqlite3` via `get_db()`.
- Parameterized queries only (`?` placeholders). Never use f-strings in SQL.
- Passwords are hashed with werkzeug. Auth is unchanged in this step.
- Use CSS variables and never hardcode hex values.
- All templates extend `base.html`. No inline styles.
- DB logic lives only in `database/db.py`. The route parses the form, validates, calls
  `create_expense`, then redirects or re-renders.
- `user_id` always comes from the session (`signed_in_user()`) and never from form data.
- Validate on the server even though the HTML has `required`, `min` and so on:
  - `amount` must parse as a number, be greater than 0 and at most 10,000,000, and is
    rounded to 2 decimal places.
  - `category` must be one of `CATEGORIES`, matched exactly.
  - `date` must parse with `datetime.strptime(value, "%Y-%m-%d")`. Reuse the existing
    `parse_iso_date()` helper in `app.py`.
  - `description` is stripped and at most 200 characters. An empty value is stored as
    `NULL`. The profile already shows "No description" for `NULL`.
- On a validation error, re-render `add_expense.html` with the error and the
  submitted values, and return status 400. Don't use `abort()`; this follows the
  `register()` pattern.
- On success, `flash("Expense added.", "success")` and redirect to `url_for("profile")`
  (Post/Redirect/Get, so refreshing doesn't double-submit).
- Every link and form action uses `url_for()`.
- Do not implement the edit (Step 8) or delete (Step 9) stubs.

## Definition of done
- [ ] Visiting `/expenses/add` while signed out redirects to `/login`. A `POST` while
  signed out also redirects and inserts nothing.
- [ ] Visiting `/expenses/add` while signed in shows the form, with today's date
  prefilled and all 7 categories in the dropdown
- [ ] The profile page has an "Add expense" button that opens the form
- [ ] Submitting a valid expense redirects to `/profile`, which shows "Expense added."
  and lists the new expense under recent transactions with the ₹ amount
- [ ] The new expense is included in the profile totals and category breakdown, and
  respects the Step 6 date filter
- [ ] Submitting with no description saves the expense, and the profile shows "No description"
- [ ] Submitting an amount of 0, a negative amount, or a non-numeric amount shows an
  error, keeps the other entered values, and saves nothing
- [ ] Submitting a category not in the list (e.g. a tampered request) shows an error
  and saves nothing
- [ ] Submitting a malformed or missing date shows an error and saves nothing
- [ ] Submitting a description longer than 200 characters shows an error and saves nothing
- [ ] An expense added by one user never appears on another user's profile
- [ ] Refreshing the profile page after adding an expense does not create a duplicate
- [ ] The "Cancel" link returns to `/profile` without saving
