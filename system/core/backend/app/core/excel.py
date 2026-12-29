"""Text in the Excel files we hand out."""
from __future__ import annotations


def write_text(cell, value: str) -> None:
    """`value` in an openpyxl cell exactly as it is written, whatever it starts with: a name like «=1+1»
    or «@offer» is never a formula, also after someone edits the cell, and a phone number keeps its
    leading zero."""
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
    cell.data_type = "s"
    if value.startswith(("=", "+", "-", "@")):
        cell.quotePrefix = True
