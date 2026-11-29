"""Admin layout studio (migration step 7, docs/modular-core-exploration.md §5.4-5.5).

A platform admin edits an activity's menu, home and dashboard per role. The file
(`activities/<id>/layout.json`) stays the shipped default; what the studio publishes is a
database override that takes effect at resolve time, per workspace role. Drafts sit beside the
published copy until publish, the same draft/publish model as site pages (ADR-015).
"""
