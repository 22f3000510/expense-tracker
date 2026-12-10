# Spec: Login and Logout

## Overview
Let registered users sign in and sign out. Today, `GET /login` only shows `login.html`: the form posts to a hardcoded `/login` URL with no POST handler, and `/logout` is a stub that returns a plain string. This step adds a `POST /login` handler that looks up the user by email and checks the password with werkzeug's `check_password_hash`. On success it starts a Flask session holding the user's `id` and `name`. `/logout` clears the session. The navbar in `base.html` changes with login state: signed-out visitors see "Sign in" / "Get started", and signed-in users see their name and "Sign out". This is the first step with a logged-in user, which the profile page (Step 4) and all expense routes (Steps 7–9) need.

## Depends on
- **Step 1: Database setup.** Provides `get_db()` and the `users` table, plus the seeded `demo@spendly.com` / `demo123` account.
- **Step 2: Registration.** Provides `get_user_by_email(email)`, `app.secret_key` (Flask sessions need it), the flash-message block in `login.html`, and the `.auth-error` / `.auth-success` styles.

## Routes
- `GET /login`: show the sign-in form. Public. If the visitor is already signed in (`"user_id"` in `session`), redirect to `landing` instead.
- `POST /login`: read `email` (trimmed, lowercased) and `password` (not trimmed). On success, call `session.clear()`, set `session["user_id"]` and `session["user_name"]`, flash "Welcome back, <name>." and redirect to `landing`. On failure, show `login.html` again with the generic error "Invalid email or password." and the email filled in, status 401. Use the same message whether the email is unknown or the password is wrong. Public.
- `GET /logout`: call `session.clear()`, flash "You have been signed out." and redirect to `landing`. Works whether or not the visitor is signed in. Public. (This replaces the Step 3 stub.)

Redirect to `landing` after login for now. `/profile` is still a stub, and Step 4 will change the redirect target.

## Database changes
No database changes. The `users` table already has `id`, `name`, `email` and `password_hash`, and `get_user_by_email()` from Step 2 returns everything login needs. Add no new helpers to `database/db.py`.

## Templates
- **Create:** none.
- **Modify:**
  - `templates/login.html`
    - Change `action="/login"` to `action="{{ url_for('login') }}"`. CLAUDE.md does not allow hardcoded URLs.
    - Fill the email input from the template variable `email` after a failed attempt (`value="{{ email or '' }}"`). Never fill in the password.
  - `templates/base.html`
    - In `.nav-links`, if `session.user_id` is set, show the user's name (`session.user_name`) and a "Sign out" link to `url_for('logout')`. Otherwise show the current "Sign in" and "Get started" links.
    - Show flashed messages that no page template has already shown, so "You have been signed out." and "Welcome back" appear on the landing page. Put one block above `{% block content %}` with `.auth-success` / `.auth-error` styling. `login.html` already calls `get_flashed_messages()`. Since Flask clears messages once they are read, make sure no message appears twice on the login page. For example, let `login.html` override a `{% block flash %}` that `base.html` defines.

## Files to change
- `app.py`
  - Import `session` from flask, and `check_password_hash` from `werkzeug.security`.
  - Change `login()` to `@app.route("/login", methods=["GET", "POST"])` and add the POST handling described above.
  - Replace the `logout()` stub with the real implementation, and move it out of the "Placeholder routes" section.
- `templates/login.html`: see Templates.
- `templates/base.html`: see Templates.
- `static/css/style.css`: add styles for the signed-in navbar (for example `.nav-user`) and for the global flash container, using CSS variables only.
- `CLAUDE.md`: update the route table, setting `GET/POST /login` and `GET /logout` to Implemented (Step 3).

## Files to create
- `tests/test_login_logout.py`: tests using the Flask test client against a temporary database. Patch `database.db.DB_PATH` to a `tmp_path` file, as `tests/test_registration.py` does.

## New dependencies
No new dependencies. `flask` (sessions) and `werkzeug` (`check_password_hash`) are already in `requirements.txt`.

## Rules for implementation
- No SQLAlchemy or other ORMs.
- Parameterised queries only (`?` placeholders). No f-strings or `%` formatting in SQL.
- Check passwords with `werkzeug.security.check_password_hash`. Never compare plain text, and never store or log passwords.
- Use CSS variables. Never hardcode hex values.
- All templates extend `base.html`.
- No database code in `app.py`. The route calls only `get_user_by_email`.
- Use `url_for()` for every redirect, form action and template link.
- Call `session.clear()` before setting session keys on login, to prevent session fixation.
- Store only `user_id` and `user_name` in the session. Never store the password hash or the email.
- Use one generic error for an unknown email and for a wrong password, so the form does not reveal which emails are registered.
- Leave email validation to the database lookup: a badly formed or empty email simply finds no user and gets the generic error with status 401.
- Do not implement `/profile`, the expense routes or a `login_required` decorator. Those belong to later steps.
- Do not change `register()`, apart from what the shared `base.html` flash block requires.
- The app keeps running on port 5001.

## Definition of done
- [ ] `GET /login` shows the form, and its `action` comes from `url_for` (no hardcoded `/login`).
- [ ] Signing in as `demo@spendly.com` / `demo123` redirects to `/` and shows "Welcome back, Demo User." The navbar shows "Demo User" and "Sign out" instead of "Sign in" / "Get started".
- [ ] Signing in with the email in different capitalisation (`DEMO@Spendly.com`) also works.
- [ ] A wrong password shows the form again with "Invalid email or password." (status 401), the email still filled in and the password field empty.
- [ ] An email that is not registered shows exactly the same error and status as a wrong password.
- [ ] After login, the session cookie holds `user_id` and `user_name` and no password data.
- [ ] Visiting `/login` while signed in redirects to `/`.
- [ ] Clicking "Sign out" redirects to `/`, shows "You have been signed out." once, and the navbar goes back to "Sign in" / "Get started".
- [ ] `GET /logout` while signed out still redirects to `/` without an error.
- [ ] A newly registered account (Step 2 flow) can sign in right after registering, and "Account created, please sign in." still appears exactly once on the login page.
- [ ] No hardcoded colours in any new CSS.
- [ ] `pytest` passes, including the new `tests/test_login_logout.py` and the existing `tests/test_db.py` and `tests/test_registration.py`.
- [ ] `python app.py` starts on port 5001 without errors.
