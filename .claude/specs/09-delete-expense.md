# Spec: Delete Expense

## Overview
Step 9 replaces the last stub, `/expenses/<id>/delete`, so signed-in users can
remove expenses they no longer want: duplicates, test entries, or things they
recorded by mistake. With Steps 7 and 8 users can add and edit, and this step
completes create/read/update/delete for expenses. Deleting is permanent, so it
happens in two steps:
1. A **GET** shows a confirmation page summarising the expense (amount, category,
   date, description).
2. Only a **POST** from that page's "Delete expense" button removes the row.

After deleting, the user returns to `/profile` with a success flash. The expense
disappears from the transactions table, the totals, the date filter and analytics.
As with editing, users can only ever see or delete their own expenses: a
missing id or another user's id returns 404.

## Depends on
- Step 1: Database setup (`expenses` table)
- Step 3: Login and logout (`signed_in_user()`)
- Steps 4–6: Profile page (the transactions table, with its actions column)
- Step 7: Add expense (`add_expense.css` form styles, the `.form-actions` row)
- Step 8: Edit expense (`get_expense()`, the `.col-actions` Edit column, `edit_expense.html`)

## Routes
- `GET /expenses/<int:id>/delete` shows a confirmation page for the expense. Logged-in, owner only.
- `POST /expenses/<int:id>/delete` deletes the expense, flashes success and redirects
  to `/profile`. Logged-in, owner only.

The existing stub becomes `methods=["GET", "POST"]` and keeps the view name
`delete_expense` and the route variable `id`.
- Signed-out users are redirected to `/login` for both methods.
- A missing id or another user's id triggers `abort(404)` for both methods. The response is the same either way.
- A GET must **never** delete anything. Link prefetchers, crawlers and accidental
  clicks must not destroy data.

## Database changes
No database changes.

New helper in `database/db.py`:
- `delete_expense(user_id, expense_id)` runs `DELETE FROM expenses WHERE id = ? AND user_id = ?`
  and returns `True` if a row was deleted (`cursor.rowcount == 1`).

Reuse the existing `get_expense(user_id, expense_id)` (Step 8) to load the
expense for the confirmation page and for the ownership check.

## Templates
- **Create** `templates/delete_expense.html`:
  - It extends `base.html` and links `css/add_expense.css`.
  - It uses the same auth layout as the add and edit forms.
  - Heading: "Delete this expense?" Subtitle: "This can't be undone."
  - A summary of the expense: the formatted ₹ amount, a category badge, the date, and
    the description (or "No description").
  - A form that posts to `url_for('delete_expense', id=expense.id)`, containing a
    `.form-actions` row with:
    - a danger-styled "Delete expense" submit button
    - a "Cancel" link back to `url_for('edit_expense', id=expense.id)`
- **Modify** `templates/profile.html`: in each transaction row's `.col-actions`
  cell, add a "Delete" link (`url_for('delete_expense', id=tx.id)`,
  `aria-label="Delete <description>"`) next to "Edit".
- **Modify** `templates/edit_expense.html`: add a "Delete this expense" link below
  the form, pointing to the confirmation page.

## Files to change
- `app.py`:
  - The `delete_expense(id)` stub becomes a GET/POST route.
  - Import `delete_expense` from `database.db` under an alias such as `db_delete_expense`,
    because the view function already has that name. Alternatively, name the DB helper
    `remove_expense`. Pick one and keep it consistent.
  - On GET, pass `expense_view(row)` to the template.
- `database/db.py`: add the delete helper.
- `templates/profile.html`: add the Delete link to the actions column.
- `templates/edit_expense.html`: add the "Delete this expense" link.
- `static/css/add_expense.css`: add the `.btn-danger` button (`var(--danger)` /
  `var(--danger-light)`), the expense summary block styles, and the edit page's delete link style.
- `static/css/profile.css`: space the Edit and Delete links in `.col-actions`
  (and in the ≤600px layout). Style the Delete link in a muted or danger colour so it
  reads as secondary to Edit.
- `CLAUDE.md`: mark `GET/POST /expenses/<id>/delete` as Implemented — Step 9.

## Files to create
- `templates/delete_expense.html`
- `tests/test_delete_expense.py`

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs. Use raw `sqlite3` through `get_db()`.
- Parameterised queries only (`?` placeholders). Never use f-strings in SQL.
- Passwords are hashed with werkzeug. Auth is unchanged in this step.
- Use CSS variables. Never hardcode hex values.
- All templates extend `base.html`. No inline styles.
- DB logic lives only in `database/db.py`.
- **Deletion happens only on POST.** A GET renders the confirmation page and nothing else.
- **Ownership is enforced in SQL.** The delete query filters on the session's `user_id`
  (from `signed_in_user()`), never on a value taken from the form or the query string.
- Check ownership first. A missing expense and another user's expense both get
  `abort(404)` for GET and POST, and a POST against another user's expense must leave it in place.
- If the DB helper returns `False` on POST (the row vanished between the check and
  the delete), `abort(404)`.
- On success, call `flash("Expense deleted.", "success")` and redirect to `url_for("profile")`
  (Post/Redirect/Get).
- Every link and form action uses `url_for()`.
- Don't add JavaScript `confirm()` dialogs. The confirmation page is the confirmation.

## Definition of done
- [ ] Each row in the profile's transactions table has a "Delete" link next to "Edit"
- [ ] The edit page has a "Delete this expense" link that opens the confirmation page
- [ ] Visiting `/expenses/<id>/delete` while signed out redirects to `/login`. A `POST`
  while signed out also redirects and deletes nothing
- [ ] Visiting `/expenses/<id>/delete` while signed in shows a confirmation page with the
  expense's ₹ amount, category, date and description, and **does not delete it**
- [ ] Clicking "Delete expense" removes the expense and redirects to `/profile`, which
  shows "Expense deleted." The expense no longer appears in the table
- [ ] After deleting, the profile totals, category breakdown, date filter and analytics no
  longer include the expense
- [ ] Clicking "Cancel" on the confirmation page returns to the edit page and deletes nothing
- [ ] Visiting or posting to the delete page of an expense id that doesn't exist returns 404
- [ ] Visiting or posting to the delete page of another user's expense returns 404, and
  their expense still exists
- [ ] Posting to the delete URL of an already-deleted expense returns 404
- [ ] Deleting one expense leaves the user's other expenses untouched
- [ ] On a narrow screen (≤600px) the Edit and Delete links are both visible and tappable
