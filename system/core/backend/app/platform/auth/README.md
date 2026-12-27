# auth

Sign-in, sessions and users: `router.py` combines `routes/auth.py` (/auth, workspace sign-in), `routes/owner_login.py` (/account, owners on the app's /login) and `routes/users.py` (/users); `services/auth.py`, `services/owners.py`. Tokens and passwords: `security.py` (each kind of token signed with its own key from `app/core/keys.py`; the admin API's sessions are its own, `app.state.session_key` in `admin/backend/main.py`). The two panels' sessions are httpOnly cookies on their own APIs: `cookie_session.py`, `admin_session.py`, `owner_session.py`.
