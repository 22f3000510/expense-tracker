# CLAUDE.md

## Project overview

Spendly is a lightweight personal expense tracker built with Flask and SQLite.

---

## Architecture
```
spendly/
├── app.py              # All routes — single file, no blueprints
├── database/
│   └── db.py           # SQLite helpers: get_db(), init_db(), seed_db()
├── templates/
│   ├── base.html       # Shared layout — all templates must extend this
│   └── *.html          # One template per page
├── static/
│   ├── css/
│   │   ├── style.css       # Global styles
│   │   └── landing.css     # Landing-page-only styles
│   └── js/
│       └── main.js         # Vanilla JS only
└── requirements.txt
```

**Where things belong:**
- New routes → `app.py` only, no blueprints
- DB logic → `database/db.py` only, never inline in routes
- New pages → new `.html` file extending `base.html`
- Page-specific styles → new `.css` file, not inline `<style>` tags

---

## Code style

- Python: PEP 8, snake_case for all variables and functions
- Templates: Jinja2 with `url_for()` for every internal link — never hardcode URLs
- Route functions: one responsibility only — fetch data, render template, done
- DB queries: always use parameterized queries (`?` placeholders) — never f-strings in SQL
- Error handling: use `abort()` for HTTP errors, not bare `return "error string"`

---

## Tech constraints

- **Flask only** — no FastAPI, no Django, no other web frameworks
- **SQLite only** — no PostgreSQL, no SQLAlchemy ORM, no external DB
- **Vanilla JS only** — no React, no jQuery, no npm packages
- **No new pip packages** — work within `requirements.txt` as-is unless explicitly told otherwise
- Python 3.10+ assumed — f-strings and `match` statements are fine

---

## Subagent Policy
- Always use a builtin explore subagent for codebase exploration 
  before implementing any new feature
- Always use a subagent to verify test results 
  after any implementation
- When asked to plan, delegate codebase research 
  to a subagent before presenting the plan
- always use a builtin plan subagent in plan mode

---

## Commands
```bash
# Setup
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Run dev server (port 5001)
python app.py

# Run all tests
pytest

# Run a specific test file
pytest tests/test_foo.py

# Run a specific test by name
pytest -k "test_name"

# Run tests with output visible
pytest -s
```

---

## Implemented vs stub routes

| Route | Status |
|---|---|
| `GET /` | Implemented — renders `landing.html` |
| `GET/POST /register` | Implemented — Step 2 (validates, hashes password, creates user, redirects to login) |
| `GET/POST /login` | Implemented — Step 3 (checks password hash, starts session, redirects to landing) |
| `GET /logout` | Implemented — Step 3 (clears session, redirects to landing) |
| `GET /profile` | Implemented — Steps 5–6 (logged-in only; renders `profile.html` from the user's DB data, links to analytics; date filter, see below) |
| `GET /analytics` | Implemented — Step 5 (logged-in only; renders `analytics.html`: month stats, charts, category table) |
| `GET/POST /expenses/add` | Implemented — Step 7 (logged-in only; validates amount/category/date/description, saves via `create_expense`, flashes and redirects to profile; invalid input re-renders the form with 400) |
| `GET/POST /expenses/<id>/edit` | Implemented — Step 8 (logged-in, owner only; pre-filled form via shared `partials/expense_fields.html`, reuses `validate_expense`, `update_expense` filters on `user_id` in SQL; missing or not-yours → 404; invalid input re-renders with 400; flashes and redirects to profile) |
| `GET/POST /expenses/<id>/delete` | Implemented — Step 9 (logged-in, owner only; GET shows the `delete_expense.html` confirmation page and never deletes; POST runs `remove_expense`, which filters on `user_id` in SQL; missing or not-yours → 404; flashes "Expense deleted." and redirects to profile) |

`/profile` date filter (Step 6):
- Optional `date_from` / `date_to` query params, inclusive `YYYY-MM-DD`; they filter stats, breakdown and transactions
- Presets: This Month (1st–last day), Last 3 Months, Last 6 Months, All Time (bare `/profile`)
- Missing, partial or malformed params → All Time; reversed range → flash error + All Time

**Do not implement a stub route unless the active task explicitly targets that step.**

---

## Warnings and things to avoid

- **Never use raw string returns for stub routes** once a step is implemented — always render a template
- **Never hardcode URLs** in templates — always use `url_for()`
- **Never put DB logic in route functions** — it belongs in `database/db.py`
- **Never install new packages** mid-feature without flagging it — keep `requirements.txt` in sync
- **Never use JS frameworks** — the frontend is intentionally vanilla
- **`database/db.py` is currently empty** — do not assume helpers exist until the step that implements them
- **FK enforcement is manual** — SQLite foreign keys are off by default; `get_db()` must run `PRAGMA foreign_keys = ON` on every connection
- The app runs on **port 5001**, not the Flask default 5000 — don't change this