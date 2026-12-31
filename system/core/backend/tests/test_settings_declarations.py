"""What every settings.json must hold to (ADR-022, docs/MODULE_STANDARD.md "Settings pages"): the settings
belong to their owners, and the frame that draws them names none.

A failure here says which owner and which setting. The routes are tested in
system/erp/backend/tests/test_settings_pages.py.
"""
import json
import re
from pathlib import Path

import pytest

from app.framework import settings as frame
from app.framework.loader import STORED_TYPES, manifest_index, registry
from app.framework.settings import SHOWN_TYPES, Owner, layout, owners

ROOT = Path(__file__).resolve().parents[4]
SYSTEM = ROOT / "system"
FRONT = SYSTEM / "erp/frontend/src"

ARABIC, LATIN = re.compile(r"[\u0600-\u06FF]"), re.compile(r"[A-Za-z]")
KEY = re.compile(r"^[a-z][a-z0-9_]*$")
TYPES = {*SHOWN_TYPES, "notice", "link"}
# Every key a declaration may hold: one the frame doesn't know would be ignored without a word.
KEYS = {
    "group": {"id", "order", "folded", "title", "title_en"},
    "page": {"id", "group", "order", "icon", "title", "title_en", "intro", "intro_en", "view", "to", "permission", "words", "only", "preview", "each"},
    "section": {"page", "id", "order", "permission", "title", "title_en", "note", "note_en", "words", "advanced", "view",
                "optional", "only", "preview", "beside", "each", "needs", "settings"},
    "setting": {"key", "type", "order", "default", "permission", "label", "label_en", "help", "help_en", "words", "read_by",
                "options", "min", "max", "whole", "unit", "unit_en", "placeholder", "suggest", "ltr", "beside", "needs", "grant", "not_granted", "not_granted_en",
                "missing", "missing_en", "told", "view", "to", "also_on", "now", "now_en", "only"},
    "option": {"value", "label", "label_en", "help", "help_en", "mm"},
    # What a page's settings make, shown beside it: the box is the page's, each document in it a section's.
    "preview box": {"title", "title_en", "open", "open_en", "note", "note_en", "source"},
    "preview": {"title", "title_en", "note", "note_en", "view"},
    # The column of switches next to a section's fields.
    "beside": {"title", "title_en", "label", "label_en", "on", "on_en", "off", "off_en"},
}
TEXTS = ("title", "intro", "note", "label", "help", "unit", "open", "missing", "not_granted", "on", "off")

OWNERS = {o.id: o for o in owners()}
GROUPS = [(o, g) for o in owners() for g in o.declared.get("groups", [])]
PAGES = [(o, p) for o in owners() for p in o.declared.get("pages", [])]
SECTIONS = [(o, s) for o in owners() for s in o.declared.get("sections", [])]
SETTINGS = [(o, sec, s) for o, sec in SECTIONS for s in sec.get("settings", [])]
PAGE_OWNER = {p["id"]: o for o, p in PAGES}


def _name(owner: Owner, setting: dict) -> str:
    return f"{owner.id}.{setting['key']}"


def _all_entries():
    """(what, where, entry) for everything declared."""
    yield from (("group", f"{o.id}: group {g['id']}", g) for o, g in GROUPS)
    yield from (("page", f"{o.id}: page {p['id']}", p) for o, p in PAGES)
    yield from (("section", f"{o.id}: section {s['page']}/{s['id']}", s) for o, s in SECTIONS)
    yield from (("preview box", f"{o.id}: page {p['id']}'s preview", p["preview"]) for o, p in PAGES if "preview" in p)
    yield from (("preview", f"{o.id}: section {s['page']}/{s['id']}'s preview", s["preview"]) for o, s in SECTIONS if "preview" in s)
    yield from (("beside", f"{o.id}: section {s['page']}/{s['id']}'s switches", s["beside"]) for o, s in SECTIONS if "beside" in s)
    for o, _, s in SETTINGS:
        yield "setting", _name(o, s), s
        yield from (("option", f"{_name(o, s)}: {opt.get('value')}", opt) for opt in s.get("options", []))


def test_something_is_declared():
    assert len(PAGES) > 5 and len(SETTINGS) > 10


def test_only_known_keys_and_types():
    wrong = [f"{where}: {sorted(set(entry) - KEYS[what])}" for what, where, entry in _all_entries() if set(entry) - KEYS[what]]
    wrong += [f"{o.id}: {sorted(set(o.declared) - {'groups', 'pages', 'sections'})}" for o in owners()
              if set(o.declared) - {"groups", "pages", "sections"}]
    wrong += [f"{_name(o, s)}: type {s.get('type')}" for o, _, s in SETTINGS if s.get("type") not in TYPES]
    wrong += [f"{_name(o, s)}: key" for o, _, s in SETTINGS if not KEY.match(s["key"])]
    wrong += [f"{_name(o, s)}: a choice needs its options" for o, _, s in SETTINGS if (s["type"] in ("choice", "many")) != bool(s.get("options"))]
    wrong += [f"{_name(o, s)}: a link needs where it goes" for o, _, s in SETTINGS if (s["type"] == "link") != bool(s.get("to"))]
    assert wrong == []


def test_names_are_unique():
    for names in ([p["id"] for _, p in PAGES], [g["id"] for _, g in GROUPS], [_name(o, s) for o, _, s in SETTINGS]):
        assert sorted(names) == sorted(set(names))
    # A key can't be declared in the manifest and in settings.json too: one default would win unseen.
    twice = [f"{mid}.{f['key']}" for mid, m in manifest_index().items() for f in m.get("settings_schema", [])
             if any(o.id == mid and s["key"] == f["key"] for o, _, s in SETTINGS)]
    assert twice == []


def test_a_preview_is_whole():
    # Every section's document has the page's box to be in, all its words, and someone who draws it.
    wrong = [f"{where}: {sorted(KEYS[what] - set(entry))}" for what, where, entry in _all_entries()
             if what.startswith("preview") and KEYS[what] - set(entry) - {"view"}]
    shows = {s["page"] for _, s in SECTIONS if "preview" in s}
    assert shows and shows == {p["id"] for _, p in PAGES if "preview" in p}
    wrong += [f"page {p['id']}: no page {p['preview']['source']}" for _, p in PAGES if "preview" in p and p["preview"]["source"] not in PAGE_OWNER]
    wrong += [f"{o.id}: {s['page']}/{s['id']} is shown by the owner that places it, in its settings.py" for o, s in SECTIONS
              if "preview" in s and ("order" not in s or not ("view" in s["preview"] or hasattr(o.code(), "preview")))]
    assert wrong == []


def test_a_switch_beside_a_field_has_its_field_and_its_column():
    places = {_name(o, s): (sec["page"], sec["id"]) for o, sec, s in SETTINGS}
    columns = {(s["page"], s["id"]) for _, s in SECTIONS if "beside" in s}
    wrong = [f"{where}: {sorted(KEYS[what] - set(entry))}" for what, where, entry in _all_entries() if what == "beside" and KEYS[what] - set(entry)]
    paired = [(_name(o, s), s, (sec["page"], sec["id"])) for o, sec, s in SETTINGS if "beside" in s]
    wrong += [name for name, s, at in paired if s["type"] != "boolean" or places.get(s["beside"]) != at or at not in columns]
    assert paired and wrong == []
    assert len({s["beside"] for _, s, _ in paired}) == len(paired)  # one switch a field


def test_what_is_asked_about_each_thing_has_a_page_that_lists_it():
    lists = {p["id"]: p["each"] for _, p in PAGES if "each" in p}
    asked = [(f"{s['page']}/{s['id']}", s) for _, s in SECTIONS if "each" in s]
    assert asked and lists
    wrong = [f"{at}: the page lists no {s['each']}" for at, s in asked if s["each"] not in lists.get(s["page"], {})]
    # It is drawn beside each thing: a number, its name and its unit. More than that needs its own drawing first.
    wrong += [f"{at}: {s['key']}" for at, sec in asked for s in sec["settings"] if s["type"] != "number"]
    wrong += [f"{at}: {sorted(set(sec) & {'title', 'note', 'view', 'beside', 'preview', 'advanced'})}" for at, sec in asked
              if set(sec) & {"title", "note", "view", "beside", "preview", "advanced"}]
    # One about a permission rests, and says so, beside whatever isn't given it.
    from app.platform.permissions.access import all_permissions

    about = [(_name(o, s), sec, s) for o, sec, s in SETTINGS if "grant" in s or "not_granted" in s]
    assert about
    wrong += [name for name, sec, s in about if "each" not in sec or "not_granted" not in s or s.get("grant") not in all_permissions()]
    assert wrong == []


def test_what_a_setting_needs_is_a_switch_or_a_choice_on_its_page():
    switches = {_name(o, s): sec["page"] for o, sec, s in SETTINGS if s["type"] == "boolean"}
    switches |= {f"{_name(o, s)}={option['value']}": sec["page"] for o, sec, s in SETTINGS if s["type"] == "choice" for option in s["options"]}
    paired = [(_name(o, s), s["needs"], sec["page"]) for o, sec, s in SETTINGS if "needs" in s]
    paired += [(f"{sec['page']}/{sec['id']}", sec["needs"], sec["page"]) for _, sec in SECTIONS if "." in sec.get("needs", "")]
    # A whole section rests on one that is always there to be changed.
    resting = {_name(o, s) for o, sec, s in SETTINGS if "needs" in sec or "needs" in s}
    assert not [sec["id"] for _, sec in SECTIONS if sec.get("needs", "").partition("=")[0] in resting]
    assert paired and not [name for name, needs, page in paired if needs == name or switches.get(needs) != page]


def test_what_a_section_needs_is_something_a_workspace_may_not_have_yet():
    # The word a screen says it with (framework/screens.py); one with a dot names a setting, as above.
    assert {s["needs"] for _, s in SECTIONS if "." not in s.get("needs", ".")} == {"branches"}
    active, granted = [o.id for o in OWNERS.values()], frozenset({"*", "settings"})

    def branches(**has) -> list[dict]:
        return [s for s in frame.layout(active, granted, **has)["sections"] if (s["page"], s["id"]) == ("repairs", "branches")]
    assert [s.get("needs") for s in branches()] == [None], "answered here: the screen looks for a setting of that name"
    assert branches(without=frozenset({"branches"})) == []


def test_only_an_empty_text_is_offered_words():
    # Said in the shop's name: its own tap writes them, and what it saves can't be refused.
    wrong = [f"{_name(o, s)}: suggest" for o, _, s in SETTINGS if "suggest" in s and (
        s["type"] not in ("text", "long_text") or s["default"] or frame.problem(s, s["suggest"]))]
    # A module's own store takes a shorter text: a longer one is kept by its settings.py.
    wrong += [f"{_name(o, s)}: max" for o, _, s in SETTINGS if s["type"] in ("text", "long_text") and "max" in s and not o.code()]
    assert wrong == []


def test_every_default_fits_its_setting():
    wrong = [f"{_name(o, s)}: {frame.problem(s, s['default'])}" for o, _, s in SETTINGS
             if s["type"] in STORED_TYPES and ("default" not in s or frame.problem(s, s["default"]))]
    assert wrong == []


# ── 1. Both languages, and words to find it by ────────────────────────────────────────────────


def test_every_text_is_in_both_languages():
    missing = [f"{where}: {t}" for _, where, e in _all_entries() for t in TEXTS if e.get(t) and not (e.get(f"{t}_en") or "").strip()]
    missing += [f"{where}: {t}_en without {t}" for _, where, e in _all_entries() for t in TEXTS if e.get(f"{t}_en") and not e.get(t)]
    missing += [f"{where}: no name" for what, where, e in _all_entries()
                if what in ("group", "page") and not e.get("title") or what in ("setting", "option") and not e.get("label")]
    # Arabic pasted into the English, or the other way round.
    missing += [f"{where}: {t}_en is Arabic" for _, where, e in _all_entries() for t in TEXTS if ARABIC.search(e.get(f"{t}_en") or "")]
    missing += [f"{where}: {t} isn't Arabic" for _, where, e in _all_entries() for t in TEXTS
                if e.get(t) and not ARABIC.search(e[t]) and e[t] != "%"]
    assert missing == []


def test_how_it_is_set_now_is_said_in_both_languages():
    # A switch says itself on and off; anything else puts its value in a text.
    wrong = []
    for o, _, s in SETTINGS:
        if "now" not in s and "now_en" not in s:
            continue
        ar, en = s.get("now"), s.get("now_en")
        if s["type"] not in STORED_TYPES or type(ar) is not type(en):
            wrong.append(f"{_name(o, s)}: now")
        elif s["type"] == "boolean":
            wrong += [f"{_name(o, s)}: now is [when on, when off]"] if not (isinstance(ar, list) and len(ar) == len(en) == 2 and all(ARABIC.search(a) for a in ar) and not any(ARABIC.search(e) for e in en)) else []
        elif "{value}" not in ar or "{value}" not in en or ARABIC.search(en):
            wrong.append(f"{_name(o, s)}: now has no {{value}}, or its English is Arabic")
    assert wrong == []


def test_everything_can_be_searched_for_in_both_languages():
    # What a view or a note holds is not declared, so its page or section carries the words.
    find = [(_name(o, s), s) for o, _, s in SETTINGS]
    find += [(f"page {p['id']}", p) for _, p in PAGES if p.get("view") or p.get("to")]
    find += [(f"section {s['page']}/{s['id']}", s) for _, s in SECTIONS if s.get("view") or s.get("note")]
    wrong = [name for name, e in find if not ARABIC.search(e.get("words", "")) or not LATIN.search(e.get("words", ""))]
    assert wrong == []


# ── 2. A setting that nothing reads isn't offered ─────────────────────────────────────────────


def _not_a_reader(path: Path) -> bool:
    """Files that name a setting without obeying it: tests, declarations, the frame, settings screens."""
    return ("test" in path.name.lower() or "tests" in path.parts or "__tests__" in path.parts or path.suffix not in (".py", ".ts", ".tsx")
            or path.name == "settings.py" or "settings" in path.parts and FRONT in path.parents)


def test_a_notice_goes_to_whoever_its_page_says():
    # The page names people by a permission; the code that tells them has to ask for the same one.
    told = [(_name(o, s), s) for o, _, s in SETTINGS if "told" in s or s["type"] == "notice"]
    wrong = [f"{name}: only a notice, or the switch of one, is told to someone" for name, s in told if s["type"] not in ("notice", "boolean")]
    wrong += [f"{name}: {may} isn't asked for in {s.get('read_by')}" for name, s in told for may in s.get("told", "nobody").split("|")
              if not any(re.search(rf'"{re.escape(may)}"', (SYSTEM / f).read_text(encoding="utf-8")) for f in s.get("read_by", []))]
    assert told and wrong == []


def test_every_setting_has_a_reader():
    wrong = []
    for o, _, s in SETTINGS:
        if s["type"] not in SHOWN_TYPES or (s["type"] == "fact" and s.get("view")):  # what its owner draws obeys nobody
            continue
        if not s.get("read_by"):
            wrong.append(f"{_name(o, s)}: say who reads it (read_by)")
        for path in s.get("read_by", []):
            f = SYSTEM / path
            if not f.is_file():
                wrong.append(f"{_name(o, s)}: no file {path}")
            elif _not_a_reader(f):
                wrong.append(f"{_name(o, s)}: {path} doesn't obey it, it only shows or tests it")
            elif not re.search(rf"\b{re.escape(s['key'])}\b", f.read_text(encoding="utf-8")):
                wrong.append(f"{_name(o, s)}: {path} doesn't name it")
    assert wrong == []


# ── 3. The frame names nobody ─────────────────────────────────────────────────────────────────

FRAME = [SYSTEM / "core/backend/app/framework/settings.py", SYSTEM / "core/backend/app/platform/settings/pages_router.py",
         *(f for f in sorted((FRONT / "framework/settings").rglob("*.ts*")) if "test" not in f.name)]


def test_the_frame_names_no_module_page_or_setting():
    names = {*manifest_index(), *OWNERS, *(p["id"] for _, p in PAGES), *(g["id"] for _, g in GROUPS),
             *(s["key"] for _, _, s in SETTINGS if "_" in s["key"])}  # "name" or "phone" alone is just a word
    quoted = re.compile(r"""["'`]/?(?:settings/)?([a-z][a-z0-9_]*)(?:[./][a-z0-9_./-]*)?["'`]""")
    found = []
    for f in FRAME:
        code = re.sub(r'"""[\s\S]*?"""', "", f.read_text(encoding="utf-8"))
        # "/settings…" is the frame's own address, in its routes and its links.
        found += [f"{f.name}: {m.group(0)}" for m in quoted.finditer(code) if m.group(1) in names - {"settings"}]
        found += [f"{f.name}: {_name(o, s)}" for o, _, s in SETTINGS if re.search(rf"\b{re.escape(_name(o, s))}\b", code)]
    assert found == []


def test_the_frame_imports_no_module():
    found = []
    for f in FRAME:
        text = f.read_text(encoding="utf-8")
        found += [f"{f.name}: {m}" for m in re.findall(r"app\.(?:activities|integrations)\.[\w.]+", text)]
        found += [f"{f.name}: {m}" for m in re.findall(r"""["'](?:@app|\.\.?)/[^"']*(?:activities|platform|integrations)/[^"']*["']""", text)]
    assert found == []


# ── 4. A module that is off leaves nothing ────────────────────────────────────────────────────

EVERYTHING = frozenset(p["id"] for m in manifest_index().values() for p in m.get("permissions", []))


@pytest.mark.parametrize("off", [o.id for o in owners() if not o.always])
def test_a_module_that_is_off_leaves_nothing(off):
    seen = json.dumps(layout([m for m in manifest_index() if m != off], EVERYTHING), ensure_ascii=False)
    assert f'"name": "{off}.' not in seen
    for page in OWNERS[off].declared.get("pages", []):
        assert f'"id": "{page["id"]}", "group"' not in seen and f'"page": "{page["id"]}"' not in seen
    for text in (s["label"] for _, s in [(o, s) for o, _, s in SETTINGS if o.id == off]):
        assert text not in seen


def test_permissions_decide_what_is_there():
    everyone = layout(list(manifest_index()), EVERYTHING)
    assert {p["id"] for p in everyone["pages"]} == {p["id"] for _, p in PAGES if p.get("only") != "on_premise"}
    nobody = layout(list(manifest_index()), frozenset())
    open_to_all = {p["id"] for _, p in PAGES if p.get("view") and p["permission"] is None} | {s["page"] for _, s in SECTIONS if s["permission"] is None}
    assert {p["id"] for p in nobody["pages"]} == open_to_all and all(s["permission"] is None for _, s in SECTIONS if any(s["id"] == x["id"] and s["page"] == x["page"] for x in nobody["sections"]))


def test_a_page_with_nothing_to_set_isnt_there():
    # platform/messaging has no messages of its own: its page comes with a module that has some.
    def pages(*active):
        return {p["id"] for p in layout(list(active), EVERYTHING)["pages"]}
    assert "whatsapp" not in pages("sales", "pos") and "whatsapp" in pages("sales", "pos", "repairs")


def test_two_owners_share_one_panel():
    answer = layout(list(manifest_index()), EVERYTHING)
    keys = [(s["page"], s["id"]) for s in answer["sections"]]
    assert len(keys) == len(set(keys))
    shared = [s for s in answer["sections"] if len({r["name"].split(".")[0] for r in s["settings"]}) > 1]
    assert shared, "no panel is shared any more: this test needs another example"
    for panel in shared:
        assert panel["order"] != frame.ORDER and [r["order"] for r in panel["settings"]] == sorted(r["order"] for r in panel["settings"])


@pytest.mark.parametrize("module", [o.id for o in owners() if not o.always])
def test_a_shared_panel_keeps_its_title_whichever_modules_are_off(module):
    from app.framework.activation import with_dependencies

    titles = {(s["page"], s["id"]): s.get("title") for _, s in SECTIONS if "order" in s}
    for panel in layout(with_dependencies([module]), EVERYTHING)["sections"]:
        assert panel["order"] != frame.ORDER and panel.get("title") == titles[panel["page"], panel["id"]], (panel["page"], panel["id"])


# ── 5. A section has a page to sit on ─────────────────────────────────────────────────────────


def test_every_section_has_a_page_when_its_owner_is_on():
    from app.framework.activation import with_dependencies

    wrong = []
    for o, s in SECTIONS:
        host = PAGE_OWNER.get(s["page"])
        if host is None:
            wrong.append(f"{o.id}: no page {s['page']}")
        # `"optional": true` says the settings mean nothing without that page's module.
        elif not (host.always or host.id == o.id or host.id in with_dependencies([o.id]) or s.get("optional")):
            wrong.append(f"{o.id}: {s['page']} is {host.id}'s, which can be off while {o.id} is on")
    placed = [(s["page"], s["id"]) for _, s in SECTIONS if "order" in s]
    wrong += [f"{o.id}: one owner places panel {s['page']}/{s['id']}, with its order" for o, s in SECTIONS if placed.count((s["page"], s["id"])) != 1]
    wrong += [f"{o.id}: the title of {s['page']}/{s['id']} goes with its order" for o, s in SECTIONS if s.get("title") and "order" not in s]
    wrong += [f"{o.id}: {s['page']}/{s['id']} needs a title" for o, s in SECTIONS if not s.get("title")
              and (s.get("advanced") or (s.get("view") and s.get("settings")))]  # a view alone may say its own, or nothing at times
    assert wrong == []


# ── 6. Every name used exists ─────────────────────────────────────────────────────────────────


def test_every_name_used_exists():
    groups, panels = {g["id"] for _, g in GROUPS}, {f"{s['page']}/{s['id']}" for _, s in SECTIONS}
    wrong = [f"page {p['id']}: group {p.get('group')}" for _, p in PAGES if p.get("group") not in {*groups, None if p["id"] == "me" else ""}]
    wrong += [f"{_name(o, s)}: also_on {at}" for o, _, s in SETTINGS for at in s.get("also_on", []) if at not in panels]
    gated = [(f"section {s['page']}/{s['id']}", s, True) for _, s in SECTIONS]
    gated += [(f"page {p['id']}", p, bool(p.get("view") or p.get("to"))) for _, p in PAGES]
    gated += [(_name(o, s), s, False) for o, _, s in SETTINGS]
    for where, entry, required in gated:
        # null opens it to everyone who is signed in, on purpose; a missing permission is a slip.
        if required and "permission" not in entry:
            wrong.append(f"{where}: says no permission")
        wrong += [f"{where}: permission {p}" for p in (entry.get("permission") or "").split("|") if p and p not in EVERYTHING]
    icons = (FRONT / "lib/nav.ts").read_text(encoding="utf-8")
    wrong += [f"page {p['id']}: icon {p.get('icon')} isn't in lib/nav.ts" for _, p in PAGES if not re.search(rf"\b{p.get('icon')}\b", icons)]
    assert wrong == []


def test_every_screen_led_to_exists():
    table = json.loads((FRONT / "framework/routeTable.baseline.json").read_text(encoding="utf-8"))
    screens = {f"/{r['path'].strip('/')}" for r in table} | {f"/settings/{p['id']}" for _, p in PAGES}
    led = [(f"page {p['id']}", p["to"]) for _, p in PAGES if p.get("to")] + [(_name(o, s), s["to"]) for o, _, s in SETTINGS if s.get("to")]
    assert [f"{where}: {to}" for where, to in led if to.partition("?")[0] not in screens] == []
    # A page is a screen of its owner's, one elsewhere, or sections: never two of them.
    assert [p["id"] for _, p in PAGES if p.get("to") and (p.get("view") or any(s["page"] == p["id"] for _, s in SECTIONS))] == []


def test_the_answer_says_every_key():
    # The routes name their fields: a key left out there would never reach the app.
    from app.platform.settings.pages_router import BesideOut, GroupOut, OptionOut, PageOut, PreviewBox, PreviewTab, SectionOut, SettingOut

    for what, model in (("group", GroupOut), ("page", PageOut), ("section", SectionOut), ("setting", SettingOut), ("option", OptionOut),
                        ("preview box", PreviewBox), ("preview", PreviewTab), ("beside", BesideOut)):
        more = {"name"} if what == "setting" else set()
        assert set(model.model_fields) == KEYS[what] - set(frame.NOT_SENT) | more, what


def test_every_view_exists_and_is_used():
    # An owner's views are named in its own index.ts, under `settings`.
    offered = {}
    for f in [*FRONT.glob("activities/*/modules/*/index.ts"), *FRONT.glob("platform/*/index.ts"), *FRONT.glob("integrations/*/index.ts")]:
        block = re.search(r"\n  settings: \{\n([\s\S]*?)\n  \}", f.read_text(encoding="utf-8"))
        for view in re.findall(r'"([\w.-]+)": lazy\(', block.group(1)) if block else []:
            offered[view] = f.parent.name
    drawn = [*PAGES, *SECTIONS, *((o, s) for o, _, s in SETTINGS), *((o, s["preview"]) for o, s in SECTIONS if "preview" in s)]
    used = {e["view"]: o.id for o, e in drawn if e.get("view")}
    assert offered == used  # each declared by the owner whose folder holds it


# ── 7. The old form only shrinks ──────────────────────────────────────────────────────────────

# Settings still in a manifest's settings_schema. Nothing reads them, except helpdesk's three, which are
# only for the property and field-work prototypes. They have no page: a module's settings get one, in its
# settings.json, once something obeys them.
STILL_IN_MANIFESTS = {
    "pharmacy": 3, "kitchen_display": 4, "restaurant": 4, "whatsapp_gateway": 5, "automation_worker": 3, "core": 2,
}


def test_manifests_declare_no_new_settings():
    now = {mid: len(m["settings_schema"]) for mid, m in manifest_index().items() if m.get("settings_schema")}
    assert {m: n for m, n in now.items() if n > STILL_IN_MANIFESTS.get(m, 0)} == {}, "declare them in settings.json"


def test_a_modules_own_store_knows_its_settings():
    # `registry.get_settings` is how a module reads them, wherever they are declared.
    for o, _, s in SETTINGS:
        if o.module and s["type"] in STORED_TYPES:
            assert any(f.key == s["key"] and f.default == s["default"] for f in registry.get_manifest(o.id).settings_schema), _name(o, s)
        if not o.module and s["type"] in SHOWN_TYPES:
            assert o.code(), f"{o.id} has no manifest, so it keeps its values in a settings.py"
