# Spec: Registration

## Overview
Make the existing registration page work. Today, `GET /register` only shows `register.html`, and submitting the form does nothing: there is no POST handler. This step adds a `POST /register` handler. It checks the name, email and password, rejects emails that are already registered, saves the password as a werkzeug hash, adds the user to the `users` table, and sends the user to the login page with a success message. This is the first step that writes data from a user, and it is needed before login (Step 3) can have accounts to check.

## Depends on
- **Step 1: Database setup.** It provides `get_db()`, `init_db()` and the `users` table (`id`, `name`, `email UNIQUE`, `password_hash`, `created_at`) in `database/db.py`.

## Routes
- `GET /register`: show the empty registration form. Public. (Exists already; change it to share one view function with POST.)
- `POST /register`: check the form, create the user, and redirect to `login` with a flash message. If a check fails, show `register.html` again with an error and the name and email filled in, status 400 for invalid input or 409 for a duplicate email. Public.

## Database changes
No database changes. The `users` table from Step 1 already has everything needed: `email` is `UNIQUE NOT NULL` and `created_at` gets a default value.

Add these helper functions to `database/db.py` (functions only, no change to the tables):
- `get_user_by_email(email)` returns the matching `sqlite3.Row`, or `None`.
- `create_user(name, email, password)` hashes the password with `generate_password_hash`, inserts the row with a parameterised query, commits, and returns the new user's `id`. If another request inserts the same email at the same moment, `sqlite3.IntegrityError` should reach the caller so the route can treat it as a duplicate email.

## Templates
- **Create:** none.
- **Modify:**
  - `templates/register.html`
    - Change `action="/register"` to `action="{{ url_for('register') }}"`. CLAUDE.md does not allow hardcoded URLs.
    - Fill `name` and `email` back in from the template variables `name` and `email` after an error. Never fill in the password.
    - Add `minlength="8"` to the password input so the browser checks it too.
  - `templates/login.html`: show messages from `get_flashed_messages(with_categories=true)` above the form, so "Account created, please sign in" appears after registering.

## Files to change
- `app.py`
  - Import `request`, `redirect`, `url_for` and `flash` from flask.
  - Set `app.secret_key`, which `flash` needs. Read it from the `SECRET_KEY` environment variable and fall back to a development-only value.
  - Change `register()` to `@app.route("/register", methods=["GET", "POST"])`.
  - Import `get_user_by_email` and `create_user` from `database.db`.
- `database/db.py`: add `get_user_by_email()` and `create_user()`.
- `templates/register.html`: see Templates.
- `templates/login.html`: see Templates.
- `static/css/style.css`: add an `.auth-success` style that matches `.auth-error`, using `var(--accent)` and `var(--accent-light)`.

## Files to create
- `tests/test_registration.py`: tests using the Flask test client against a temporary database. Patch `database.db.DB_PATH` to a `tmp_path` file.

## New dependencies
No new dependencies. `flask`, `werkzeug`, `pytest` and `pytest-flask` are already in `requirements.txt`.

## Rules for implementation
- No SQLAlchemy or other ORMs.
- Parameterised queries only (`?` placeholders). No f-strings or `%` formatting in SQL.
- Hash passwords with `werkzeug.security.generate_password_hash`. Never store or log plain-text passwords.
- Use CSS variables. Never hardcode hex values.
- All templates extend `base.html`.
- No database code in `app.py`. The route calls only `get_user_by_email` and `create_user`.
- Use `url_for()` for every redirect and template link.
- Validation runs on the server; the browser `required` and `minlength` attributes are only a convenience. The rules are:
  - `name`: required after trimming spaces, at most 100 characters.
  - `email`: required after trimming, stored in lowercase, must match a basic `something@something.tld` pattern.
  - `password`: at least 8 characters, not trimmed.
- Show the same error for a duplicate email whether it was caught by `get_user_by_email` or by an `IntegrityError` from the insert.
- Do not log the user in after registering. Sessions belong to Step 3. Redirect to `login` instead.
- Do not implement `/logout`, `/profile` or other stub routes.
- The app keeps running on port 5001.

## Definition of done
- [ ] `GET /register` shows the form, and its `action` comes from `url_for` (no hardcoded `/register`).
- [ ] Submitting a valid name, email and password of 8 or more characters redirects to `/login` and shows "Account created" there.
- [ ] The new row is in `users` with the email in lowercase, and `password_hash` begins with `scrypt:` or `pbkdf2:`, never the plain password.
- [ ] `check_password_hash(row["password_hash"], "<password>")` returns `True` for the stored row.
- [ ] Registering with an email that already exists (for example `demo@spendly.com`, in any capitalisation) shows the form again with an error. No second row is added.
- [ ] An empty name, a badly formed email, or a password of 7 characters each shows the form again with a clear error, with name and email still filled in and the password field empty.
- [ ] Errors look like the existing `.auth-error` style, and the success message uses `.auth-success` with no hardcoded colours.
- [ ] `pytest` passes, including the new `tests/test_registration.py` and the existing `tests/test_db.py`.
- [ ] `python app.py` starts on port 5001 without errors.
