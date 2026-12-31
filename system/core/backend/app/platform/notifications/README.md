# notifications

In-app notifications (/notifications): `router.py`; email delivery: `service.py`.

A notification goes to one user (`user_id`) or to the whole workspace (`user_id` NULL, shared).
One's own is read and deleted on its row. A shared one is read and removed per user in
`notification_user_states` (`NotificationUserState`: `read_at`, `hidden_at`), so nobody changes it
for anyone else; the list and its counts answer `is_read` for the user asking. The shared row's own
`is_read` only means "read by everyone" from before per-user reads (v161). Removing a shared
notification for everyone, `DELETE /notifications/{id}/everyone`, needs `settings`, like sending one
by hand.

What Mizan tells a shop by itself is never shared: a cashier would read it. `write.notify_people` gives
each person who holds the permission their own, and the workspace's owner:

| Notification | Type | Who gets it |
|---|---|---|
| Nightly digest (the day's sales) | `system` | `reports` |
| Low stock (after a sale, and once a day when the ERP opens) | `low_stock` | `inventory`: a branch's shelves to who works there, the company's to who reaches every branch |
| New website order, orders waiting | `storefront_order` | `site.orders`; the old shop's: `sales` |
| Website message, service request | `site_message`, `site_request` | `site.messages`, `helpdesk:view` |
| The plan: trial, subscription, invoice limit | `billing_alert` | `settings` |
| Storage | `storage_alert` | `settings` |
| A customer's answer to a repair price | `repair_price` | `repairs:view`, `repairs:manage` |
| A closed shift's difference changed | `shift_alert` | `supervise`, and whoever closed it |
| Goods on their way to a branch | `transfer_coming` | `operations:receive`, `operations`, who work there; with nobody there, who reach every branch |
| A transfer that didn't arrive as sent | `transfer_difference` | `operations:approve`, who reach both branches |
| A branch asks another for goods | `request_new` | who may approve it for the branch it asks |
| An approved request ended before it was sent | `request_cancelled` | who prepares it in that branch |
| A request for goods refused, or approved with less | `request_refused`, `request_lowered` | whoever asked |
| Books and balances differ | `accounting_reconciliation` | `accounting:view` |
| An invoice emailed | `invoice_sent` | whoever sent it |
| Clinic referral, emergency access | `clinic_referral`, `clinic_break_glass` | the doctor, `clinic:privacy` |

Shared: a change of the business activity, and what a person sends by hand to everyone.
