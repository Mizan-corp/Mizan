# Migrations

This module's own database migrations: `<yyyymmdd>_<nn>_<what>.sql`, e.g. `20270115_01_cards.sql`. They run
by date and number, once per database, and a merged one never changes. One that needs Python holds a single
line, `python:<module>:<function>`. The rules: `docs/DATABASE_DESIGN.md`, "Migrations".
