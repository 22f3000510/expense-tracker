# Spec: Edit Expense

## Overview
Step 8 replaces the `/expenses/<id>/edit` stub with a working edit form, so
signed-in users can fix mistakes in expenses they have recorded. Step 7 lets
users add expenses, but a typo in the amount, category or date stays wrong in the
profile totals, the date filter and analytics. Each row in the profile's recent
transactions table gets an "Edit" link. The link opens a form, pre-filled with
the expense's current values, that uses the same fields and validation rules as
"Add expense". Saving updates the row and returns the user to `/profile` with a
success flash. Users can only ever see or change their own expenses. Any other
id, including another user's expense, returns 404.

## Depends on
- Step 1: Database setup (`expenses` table, `CATEGORIES`)
- Step 3: Login and logout (`signed_in_user()`)
- Steps 4–6: Profile page (recent transactions table, which is where the Edit links go)
- Step 7: Add expense (`validate_expense()`, `add_expense.html`, `add_expense.css`, all reused here)

## Routes
- `GET /expenses/<int:id>/edit` — show the edit form pre-filled with the expense's
  current values — logged-in, owner only
- `POST /expenses/<int:id>/edit` — validate and save the changes, flash success,
  redirect to `/profile`. On invalid input, re-render the form with a 400 status — logged-in, owner only

The existing stub becomes `methods=["GET", "POST"]`. The route stays at
`/expenses/<int:id>/edit`, and the view keeps the name `edit_expense`.

- Signed-out users are redirected to `/login`, for both methods.
- An id that doesn't exist, or that belongs to another user, calls `abort(404)`. Use the
  same response for both cases, so the response doesn't reveal which ids exist.

## Database changes
No database changes.

New helpers in `database/db.py`:
- `get_expense(user_id, expense_id)` returns the expense row
  (`id, amount, category, date, description`) only if it belongs to `user_id`,
  otherwise `None`. Query: `WHERE id = ? AND user_id = ?`.
- `update_expense(user_id, expense_id, amount, category, expense_date, description)`
  updates the row with `WHERE id = ? AND user_id = ?` and returns `True` if a row
  changed (`cursor.rowcount == 1`). An empty description is stored as `NULL`, as in
  `create_expense`.

## Templates
- **Create:** `templates/partials/expense_fields.html` holds the amount, category,
  date and description `.form-group` blocks, moved out of `add_expense.html`
  unchanged. It reads `values`, `categories` and `error` from the context.
- **Create:** `templates/edit_expense.html`:
  - It extends `base.html` and links `css/add_expense.css`.
  - It uses the same auth layout as the add form, with the heading "Edit expense".
  - It shows the error block.
  - The form posts to `url_for('edit_expense', id=expense_id)` and includes the partial.
  - The actions row has a "Save changes" submit and a "Cancel" link to `url_for('profile')`.
- **Modify:** `templates/add_expense.html` includes the partial instead of
  repeating the fields. The rendered output stays the same.
- **Modify:** `templates/profile.html` adds an "Edit" link in a new last column of the
  recent transactions table: `url_for('edit_expense', id=tx.id)`, with an
  `aria-label` like "Edit <description>". Add a visually-hidden column header and
  change the empty-state `colspan` to 5.

## Files to change
- `app.py`:
  - `expense_view()` adds `"id": row["id"]`. Both `get_recent_expenses` and
    `get_largest_expenses` already select `id`.
  - The `edit_expense(id)` stub becomes a GET/POST route that reuses
    `validate_expense()` and `EXPENSE_FIELDS`.
  - Add a small `expense_form_values(row)` helper that turns a DB row into the form's string values.
  - Import `get_expense` and `update_expense`, and `abort` from flask.
- `database/db.py`: add `get_expense()` and `update_expense()`.
- `templates/add_expense.html`: use the shared partial.
- `templates/profile.html`: add the Edit column.
- `static/css/profile.css`: style the Edit link (`.col-actions`) and fit it into the
  ≤600px grid layout of transaction rows, for example as its own grid area.
- `CLAUDE.md`: mark `GET/POST /expenses/<id>/edit` as Implemented — Step 8.

## Files to create
- `templates/edit_expense.html`
- `templates/partials/expense_fields.html`
- `tests/test_edit_expense.py`

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs. Use raw `sqlite3` via `get_db()`.
- Parameterized queries only (`?` placeholders). Never use f-strings in SQL.
- Passwords hashed with werkzeug. Auth is unchanged in this step.
- Use CSS variables. Never hardcode hex values.
- All templates extend `base.html`. No inline styles.
- DB logic lives only in `database/db.py`.
- **Ownership is enforced in SQL:** both `get_expense` and `update_expense` filter on
  `user_id` from the session (`signed_in_user()`), never from the form or the URL.
- Not found and not yours both give `abort(404)`, for GET and POST. A POST to someone
  else's expense must not change it.
- Reuse `validate_expense()` unchanged, so add and edit accept exactly the same
  input (amount > 0 and ≤ 10,000,000 rounded half-up to 2 dp, category in
  `CATEGORIES`, valid ISO date, description ≤ 200 characters, empty → NULL).
- GET pre-fills the form from the DB row: the amount formatted with 2 decimals
  (e.g. `250.50`), the stored category selected, the stored date, and the description
  (`""` for NULL).
- On a validation error, re-render with the submitted values and the error, with status 400
  (the same pattern as `register()` and `add_expense()`).
- On success, `flash("Expense updated.", "success")` and redirect to `url_for("profile")`
  (Post/Redirect/Get).
- The id isn't editable: never read an `id` or `user_id` from the form.
- Every link and form action uses `url_for()`.
- Do not implement the delete stub (Step 9).

## Definition of done
- [ ] Each row in the profile's recent transactions table has an "Edit" link to that
  expense's edit page
- [ ] Visiting `/expenses/<id>/edit` while signed out redirects to `/login`. A `POST` while
  signed out also redirects and changes nothing
- [ ] The edit form opens pre-filled with the expense's current amount, category, date and
  description. A NULL description shows as an empty field
- [ ] Changing the amount, category, date or description and saving redirects to `/profile`,
  which shows "Expense updated." and the new values
- [ ] The profile totals, category breakdown and date filter reflect the edited values
- [ ] Clearing the description and saving stores NULL, and the profile shows "No description"
- [ ] Invalid input (amount 0, negative or non-numeric; unknown category; bad date;
  description over 200 characters) shows the same errors as "Add expense", keeps the
  entered values, returns 400, and leaves the stored expense unchanged
- [ ] Visiting or posting to the edit page of an expense id that doesn't exist returns 404
- [ ] Visiting or posting to the edit page of another user's expense returns 404, and their
  expense is unchanged
- [ ] Posting a forged `user_id` or `id` form field has no effect: only the URL's expense,
  owned by the session user, is updated
- [ ] "Cancel" returns to `/profile` without saving
- [ ] The add-expense form still looks and works exactly as before (the shared partial refactor)
- [ ] On a narrow screen (≤600px) the transactions list stays readable, with the Edit link visible
