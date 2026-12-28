# Templates

Print templates: `templates/<category>/<name>.html`, rendered by the print engine (`platform/printing/engine.py`):
`{{ name }}` is replaced by the caller's value, escaped unless it is `Html`. A variant can replace a template.

- `shift_reports/shift_report_a4.html`: a shift's report.
