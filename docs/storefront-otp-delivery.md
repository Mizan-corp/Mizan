# Storefront one-time codes: delivery channels

How a storefront sign-in code reaches a visitor, what each setting does, and what
happens when the WhatsApp gateway is down. The visitor-facing rules (six digits,
five minutes, five wrong tries, one request a minute, the uniform redirect) live in
`docs/storefront-accounts-design.md`; this file is only about delivery.

The code is always written to `site_customer_codes` first, as the merchant-visible
fallback. A sender that carries it then clears `code_plain` and records `sent_via`.
A sender that is down changes nothing, so the code stays readable in the Website
tab's Customers panel for that site and the visitor still gets the same answer.

## Channels

| channel | when it is used |
| --- | --- |
| `merchant_visible` | the default. Nothing is delivered; the merchant reads the code from the panel. |
| `whatsapp` | only when `OTP_SENDER=whatsapp` and all three `OPENWA_*` values are set. |
| email | **not implemented.** Deferred until storefront visitors have an address on file. |

An email fallback cannot be built today: the sign-in form posts a phone number
only, `site_customers` is keyed by phone in E.164 with no email column, and the
only emailed codes in the product belong to platform owner accounts
(`owner_codes`), which are a different identity space. Adding it means collecting
an address on the sign-in form and changing the uniform-answer rule, which is the
owner's decision. Until then the merchant-visible panel is the fallback.

## Settings

Everything comes from the environment. No key, session id or number is committed
to the repository.

| variable | meaning |
| --- | --- |
| `OTP_SENDER` | `merchant_visible` (default) or `whatsapp`. Anything else, including unset, means merchant-visible. |
| `OPENWA_BASE_URL` | the gateway's base URL, no trailing slash needed, e.g. `http://openwa-otp:2785`. |
| `OPENWA_SESSION_ID` | the linked session's id, e.g. `5ecb7824-5a2c-4e4c-ab92-44205032c6a4`. |
| `OPENWA_API_KEY` | the gateway API key. It travels in the `X-API-Key` header, never in a URL. |
| `OTP_SENDS_PER_SHOP_HOUR` | the most codes sent for one shop in a clock hour; 60 when unset. 0 sends none. |

Example for a deployment's own environment file (not this repository):

```
OTP_SENDER=whatsapp
OPENWA_BASE_URL=http://openwa-otp:2785
OPENWA_SESSION_ID=<the linked session id>
OPENWA_API_KEY=<the gateway API key>
```

The sender stays off unless `OTP_SENDER=whatsapp` **and** all three `OPENWA_*`
values are set. A half-configured gateway is treated as a misconfiguration, not as
a reason to fail a visitor's sign-in: the merchant-visible sender is used instead.

The gateway container sits on the Mizan network and is reachable by name
(`openwa-otp`) from `mizan-api` and `mizan-web`, so the base URL uses the service
name rather than a host address.

## The ceiling on sent codes

Asking for codes is limited per phone number and per address, but one address may ask for many
numbers, and every code sent is a message somebody pays for. So a shop sends at most
`OTP_SENDS_PER_SHOP_HOUR` codes in a clock hour, whichever addresses asked (`site/send_ceiling.py`,
counted in `site_rate_hits`; a send that fails counts too, since it may have gone out). The codes
after that are not lost: each stays in the shop's list (`sent_via = 'over_ceiling'`) to be read out,
the visitor's page says the shop will pass it on, and the panel says when the limit was reached, how
many codes waited and when sending goes on. The setting is the platform's, not the shop's.

## The gateway call

```
POST {OPENWA_BASE_URL}/api/sessions/{OPENWA_SESSION_ID}/messages/send-text
X-API-Key: {OPENWA_API_KEY}
Content-Type: application/json

{"chatId": "<digits>@c.us", "text": "<short code message>"}
```

- `chatId` is the visitor's number with the leading `+` removed and `@c.us`
  appended: `+201012345678` becomes `201012345678@c.us`.
- The session's own status is read first (`GET /api/sessions/{id}`). Anything
  other than `ready` means no send is attempted at all.
- A **201 means the gateway handed the message to the socket, not that it
  arrived.** The gateway records delivered and read acks on its message rows, so
  anything that needs proof should poll the message status by id instead of
  treating 201 as delivery.
- Never send a test code to the linked number itself: a self-addressed message
  produced no ack at all, while a real outbound to a different number came back
  read inside a minute. That is a rule for tests, not a runtime check.

## When the call fails

| outcome | what happens |
| --- | --- |
| transport failure, timeout | one retry after a short pause, then the merchant-visible fallback |
| 429 or any 5xx | one retry after a short pause, then the merchant-visible fallback |
| any other 4xx (bad key, bad chat id) | no retry, merchant-visible fallback |
| session not `ready` | no send at all, merchant-visible fallback |
| 200 or 201 | recorded as sent by the whatsapp channel |

One retry is the ceiling. A gateway that is down must not turn into load, and a
visitor's request never fails because of a delivery problem: the answer is the
same uniform redirect either way, and the merchant can still read the code.

## Checking it

The tests are `website/backend/tests/test_code_sender.py`. They cover the
default-off flag, the half-configured gateway, the header and chat id, one retry
on a transient failure, no retry on a refusal, the session-not-ready path, and
the fallback on every failure case. They need no gateway and no network.
