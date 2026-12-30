"""Inventory & Supply: extension points.

Named moments (before_confirm, after_confirm, …) where variants and other modules add rules
without editing this module (ADR-006 phase 4), both in services/stock.py:

- after_movement: a stock movement was recorded (the pharmacy puts it in its batches). `sold_on`: the day a till without
  a connection sold it, when it arrives later. `counted`: a count found it on the shelf, or missing. `unseen`: the movement that took
  these goods in because they left before a count that didn't see them. `waited`: a sale that is recorded whatever is left.
- not_for_sale: what of the stock can't be sold, {(product, branch): {"expired": 3, "held": 0, "needs_date": 0}}.
- sold_undated: how much of what can be sold has no expiry date, {(product, branch): 4}.
"""
