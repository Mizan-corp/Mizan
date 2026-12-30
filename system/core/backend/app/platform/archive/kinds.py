"""The kinds of document the archive shows, and their names: app/catalog/document_kinds.json, which the archive's screen reads too.
A kind without a name in both languages fails tests/test_archive_kinds.py.

Most are what a document is filed as (models.DocType). A return is filed as an invoice and read as a return: which is which is
said by framework/archived.py (`kind_sql`)."""
import enum
import json
from pathlib import Path

NAMES: dict[str, dict[str, str]] = json.loads((Path(__file__).resolve().parents[2] / "catalog" / "document_kinds.json").read_text(encoding="utf-8"))
Kind = enum.StrEnum("Kind", {kind: kind for kind in NAMES})
