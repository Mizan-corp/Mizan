# Section types

The registry of section types for schema-2 site documents (ADR-021 D2, D3, D5). Each type has one
content schema; its variants are layouts that read the same content, so switching a variant never
loses anything.

| File | Holds |
|---|---|
| `kinds.py` | The content and settings kinds (`Text`, `RichText`, `Media`, `Link`, `List`, …): checks, rich-text cleaning, JSON Schema. |
| `declare.py` | `SectionType`, `Variant`, `Slots`, `DataSlot` and the checks on a declaration. |
| `registry.py` | Finds the types in their folders; `registry().available(active_modules)`. |
| `validate.py` | One stored section: `section_problems`, `clean_section`, `switch_variant`, `hidden_fields`, `upgrade_section`. |
| `schema.py`, `router.py` | `GET /site/sections`: the registry as JSON Schema plus editor hints. |

## Adding a type

A folder named after the type id with `-` written as `_` (`rich-text` → `rich_text/`), here for a
platform type or in `<module>/site/sections/` for a module's (offered only while the module is active):

- `__init__.py` (empty) and `section.py` defining `SECTION = SectionType(...)`;
- `presets/<id>.json`: `{name: {ar, en}, variant, content, settings}`, at least one;
- `fixtures/v<version>.json`: one whole section per schema version, kept when the version goes up.

`tests/test_site_sections.py` checks every type: its declaration, that each fixture upgrades to the
current version and passes the publish checks, that each preset is publishable and stored clean,
and that switching to any variant and back keeps the content byte for byte.

## Changing a type

Adding an optional field or a variant keeps the version. Renaming, splitting, removing or retyping a
field raises `version` by one and adds `migrations[old] = up_old_to_new`, a pure function over one
section dict; a removed field moves into `retired`. A removed variant stays declared with
`replaced_by`.

## Documents

Sections live in schema-2 documents (`site/documents.py`): pages, templates (one per system route,
holding exactly one core section) and groups (header, phone, footer, overlays), all rows of
`site_pages` with `kind` and `template`. `service.check_document` runs the checks when a document
is saved (shape, rich text cleaned, section ids unique in the site) and when it is published (also
what is missing in the page's languages).

The **site document** (`site/site_document.py`, ADR-021 D7) holds what belongs to the whole site:
theme, identity, languages, analytics ids, phone shell defaults and menus. It is the one
`site_pages` row of kind `site`, so it is drafted, published, snapshotted and restored like a
page. `POST /site/publish` («انشر») publishes every changed schema-2 document and the site
document in one transaction, after checking all of them in the site document's languages.
