# notifications

In-app notifications (/notifications): `router.py`; email delivery: `service.py`.

A notification goes to one user (`user_id`) or to the whole workspace (`user_id` NULL, shared).
One's own is read and deleted on its row. A shared one is read and removed per user in
`notification_user_states` (`NotificationUserState`: `read_at`, `hidden_at`), so nobody changes it
for anyone else; the list and its counts answer `is_read` for the user asking. The shared row's own
`is_read` only means "read by everyone" from before per-user reads (v161). Removing a shared
notification for everyone, `DELETE /notifications/{id}/everyone`, needs `settings`, like sending one
by hand.
