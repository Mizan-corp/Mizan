"""Inventory & Supply: extension points.

Named moments (before_confirm, after_confirm, …) where variants and other modules add rules
without editing this module (ADR-006 phase 4), both in services/stock.py:

- after_movement: a stock movement was recorded (the pharmacy puts it in its batches). `sold_on`: the day a till without
  a connection sold it, when it arrives later.
- not_for_sale: what of the stock can't be sold, {(product, branch): {"expired": 3, "held": 0}}.
"""
