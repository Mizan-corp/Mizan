# Templates

Print templates: `templates/<category>/<name>.html`, rendered by the print engine (`platform/printing/engine.py`):
`{{ name }}` is replaced by the caller's value, escaped unless it is `Html`. A variant can replace a template.

- `receipts/thermal_receipt_80mm.html`, `receipts/thermal_receipt_58mm.html`: the till's receipt and its
  return, in Arabic or English (`platform/printing/routes/receipt.py` fills them; the printer settings pick one).
