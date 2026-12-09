# Validating a service request without creating one

2026-12-09. The services form on a published site could only be proven end to end by
creating a real enquiry in the merchant's Help Desk. That is a write to a live tenant, so
nobody could check the form's validation without leaving a row behind. This is the hook that
makes it checkable.

## How to ask

Post the form as usual, with one extra key:

```
POST /requests/{slug}/{page_path}/{node_id}
validate_only=1        (or "true")
```

Everything else stays as it is: same host, same activation row, same published page, same
`service_request` node, same `name` / `phone` / `service` / `note` fields. The path, the
origin check, the body cap and the anonymous rate limits all apply unchanged, so a
validate-only post costs the same rate-limit slot as a real submit.

## What it answers

`200` with JSON, either way:

```json
{"valid": true,  "errors": [], "service": "Bathroom repair"}
{"valid": false, "errors": [{"field": "phone", "error": "too_short"}]}
```

`field` is the posted field the problem belongs to (`name`, `phone`, `service`, `note`) and
`error` is one of `required`, `too_long`, `too_short`, `invalid` (not a uuid) or `unknown`
(not a service the merchant published). It is a list because every problem is reported, not
just the first. The status is 200 in both cases: the request succeeded, and `valid` is the
answer.

A valid answer also names the offering the provider re-read, so a caller can see the
merchant's own service name came back rather than the one in the body.

## What it never does

- No enquiry is created: `create_enquiry` is not called on this path.
- Nothing is committed. Every step before the answer is a read.
- It is not a silent mode. The key has to be in the request, and only `1` and `true` take the
  path; any other value is a `400` rather than a normal submit, so a typo cannot quietly
  write a record. A visitor's form never sends the key.

## The rules it runs

The route's own checks, then `validate_enquiry` in
`app/activities/general/modules/helpdesk/enquiries.py`: the same function `create_enquiry`
runs before it touches the database. So a validate-only answer covers exactly what a real
submit would accept, and the two cannot drift.

## Tests

- `website/backend/tests/test_public_requests.py`: a valid payload answers valid with the
  service name, `create_enquiry` is not awaited and nothing is committed; each refusal case
  answers its field and error; a value the key does not recognise is a `400`.
- `system/core/backend/tests/test_helpdesk_enquiries.py`: `validate_enquiry` cleans the same
  values a stored enquiry holds and refuses the same inputs `create_enquiry` refuses.

This is a test hook. It is not mentioned to visitors and it is not a feature of the form.
