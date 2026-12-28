# auth

Sign-in, sessions and users: `router.py` combines `routes/auth.py` (/auth, workspace sign-in), `routes/owner_login.py` (/account, owners on the app's /login) and `routes/users.py` (/users); `services/auth.py`, `services/owners.py`. Tokens and passwords: `security.py` (each kind of token signed with its own key from `app/core/keys.py`; the admin API's sessions are its own, `app.state.session_key` in `admin/backend/main.py`). The two panels' sessions are httpOnly cookies on their own APIs: `cookie_session.py`, `admin_session.py`, `owner_session.py`.

Stopping someone's access (`PUT /users/{id}/access`, `DELETE /users/{id}` does the same) ends every session they have
at once and keeps their name, work and roles; an open shift waits for a manager to count it. Letting them back in
gives the same access, a new sign-in, and counts in the plan's users. Both are in the audit log. Who may do it to
whom is `platform/permissions/rights.py`.
