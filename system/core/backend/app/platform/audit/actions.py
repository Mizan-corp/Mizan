"""What the audit trail's actions are called, in both languages, and what «مين عمل إيه» shows of each.

Each owner declares the actions it records, in an `audited.py` beside its code:

    KIND = MONEY                                         # its place in the page's «النوع»
    RECORDS = {"expense": Record("expenses", "description", saved=("description",))}
    DETAILS = {"amount": Detail("المبلغ", "Amount", money=True)}
    AUDITED = {"expense.approve": Action("اعتماد مصروف[ «{record}»]", "Approved an expense[ “{record}”]", shows="amount"), …}

- An action is named "<entity type>.<action>", the way it is passed to service.log. "<entity type>.*" names the
  actions of a type that have no name of their own, and "<entity type>.<action>:<detail>" a row that holds that
  detail (a sale with a discount); of several that fit, the first declared.
- In a name, {record} is what the row is about and {any detail} what the row saved. "[ «{record}»]" is left out
  when that isn't known, and "[a {record}|b]" says b instead: nothing is guessed.
- Only what DETAILS declares is ever shown, so a detail nobody declared (a customer's phone, a diagnosis)
  stays out of the page and its Excel file.
- `look` puts an action under «محتاج مراجعة», with the reason the page gives.
- `routine` leaves an ordinary day's work (a sale, signing in) out of «المهم», where the page opens. A row that is
  «محتاج مراجعة» is always in it, and so is one a name of its own describes ("sale.create:discount").

They are found here the way framework/tracking.py finds trackers, so nothing central names a module."""
from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from types import ModuleType

# The platform's own packages that record actions and have no manifest to be found by.
PLATFORM = ("auth", "exports", "imports", "permissions", "settings")


@dataclass(frozen=True)
class Kind:
    """A choice of the page's «النوع»."""
    id: str
    ar: str
    en: str


SALES = Kind("sales", "البيع", "Sales")
MONEY = Kind("money", "الفلوس", "Money")
STOCK = Kind("stock", "الأصناف والمخزون", "Products and stock")
PEOPLE = Kind("people", "الموظفين والدخول", "People and sign-ins")
SETTINGS = Kind("settings", "الإعدادات", "Settings")


@dataclass(frozen=True)
class Look:
    """Why an action is worth the owner's look: a few words for the page's list of reasons."""
    ar: str
    en: str


DISCOUNT = Look("الخصومات", "discounts")
BELOW_PRICE = Look("البيع بأقل من السعر", "sales below the price")
CANCELLED = Look("الإلغاءات", "cancellations")
SHORT = Look("العجز في الدرج أو الجرد", "shortages in the drawer or the count")
UNSAID = Look("فلوس ما اتقالش راحت فين", "cash nobody said where it went")
SOLD_SHORT = Look("البيع من غير نت بأكتر من الموجود", "offline sales of more than was in stock")


@dataclass(frozen=True)
class Record:
    """What an entity type's rows are about, by name: what the row saved (`saved`, the first it has), else
    what the record is called now, in `table`.`column`; its id is the row's, or the detail `by`."""
    table: str
    column: str = "name"
    saved: tuple[str, ...] = ()
    by: str = ""
    # Where the record opens, for who holds one of `needs`: "/products?open={id}"; {branch} is the row's.
    page: str = ""
    open_ar: str = ""
    open_en: str = ""
    needs: tuple[str, ...] = ()


@dataclass(frozen=True)
class Detail:
    ar: str
    en: str
    money: bool = False
    number: bool = False
    gap: bool = False  # counted less expected, in money: «عجز 5.00» or «زيادة 5.00»
    times: bool = False
    private: bool = False  # only that it changed is ever shown, whatever the row holds
    listed: tuple[str, str] = ("", "")  # how the list says it, where no name stands beside it: ("ناقص {n}", "{n} short")
    sign: str = ""  # before each of a list, "+" for what was added: only in an action that `shows` one or the other ("added|removed")
    # The names of stored values: {value: (Arabic, English)}, or what gives them.
    words: Mapping[str, tuple[str, str]] | Callable[[], Mapping[str, tuple[str, str]]] | None = None
    lines: str | None = None  # a list of lines, each named by its "product": the field of each to show, or "" for the line itself
    needs: tuple[str, ...] = ()  # only for who holds one of these


@dataclass(frozen=True)
class Action:
    ar: str
    en: str
    # The detail in the list: "added|removed" is the first the row has, and two say what was and what is.
    shows: str | tuple[str, str] = ""
    named: bool = False  # the list says that detail's name too: an amount nobody took, say
    changes: bool = False  # its details are changes: one without its old value was saved before those were kept
    reason: str = ""  # the detail with the reason its doer gave, or "note" for the row's own note
    look: Look | None = None
    when: str = ""  # …only then: SQL over the row's details, `d` (jsonb)
    routine: bool | str = False  # a day's usual work; or only then: SQL as in `when`
    unknown: bool = False  # nobody is known to have done it: the row's name is the account it happened to
    needs: tuple[str, ...] = ()  # shown only to who holds one of these
    kind: Kind | None = None  # when it isn't its owner's


@dataclass(frozen=True)
class Declared:
    """An action with what its owner declares beside it."""
    owner: str
    name: str
    action: Action
    kind: Kind
    details: Mapping[str, Detail]
    record: Record | None
    detail_of: Callable[[str], Detail | None] | None

    def detail(self, key: str) -> Detail | None:
        return self.details.get(key) or (self.detail_of(key) if self.detail_of else None)


@lru_cache(maxsize=1)
def owners() -> dict[str, ModuleType]:
    """{module id, or "platform/<package>": its audited.py}."""
    from app.framework.loader import APP_DIR, code_in, module_dirs

    folders = {**{f"platform/{name}": APP_DIR / "platform" / name for name in PLATFORM}, **module_dirs()}
    return {owner: importlib.import_module(dotted) for owner, folder in sorted(folders.items()) if (dotted := code_in(folder, "audited"))}


def by_owner() -> dict[str, dict[str, Action]]:
    return {owner: code.AUDITED for owner, code in owners().items()}


@lru_cache(maxsize=1)
def declared() -> dict[str, Declared]:
    """Every action, by its declared name."""
    records = {entity: record for code in owners().values() for entity, record in getattr(code, "RECORDS", {}).items()}
    out = {}
    for owner, code in owners().items():
        kind = getattr(code, "KIND", SETTINGS)
        for name, action in code.AUDITED.items():
            out[name] = Declared(owner, name, action, action.kind or kind, getattr(code, "DETAILS", {}),
                                 records.get(name.partition(".")[0]), getattr(code, "detail_of", None))
    return out


@lru_cache(maxsize=1)
def _variants() -> dict[str, list[tuple[str, Declared]]]:
    """{"sale.create": [("discount", …)]}, in the order declared."""
    out: dict[str, list[tuple[str, Declared]]] = {}
    for name, what in declared().items():
        base, _, detail = name.partition(":")
        if detail:
            out.setdefault(base, []).append((detail, what))
    return out


def is_change(value) -> bool:
    """{"from", "to"} as service.changed writes it, and not a value saved before old values were kept."""
    return isinstance(value, Mapping) and ("to" in value or "hidden" in value)


def declared_for(entity_type: str, action: str, details: Mapping | None = None) -> Declared | None:
    name = f"{entity_type}.{action}"
    for detail, what in _variants().get(name, ()):
        value = (details or {}).get(detail)
        if value and (is_change(value) or not what.action.changes):
            return what
    return declared().get(name) or declared().get(f"{entity_type}.*")


def action_of(entity_type: str, action: str) -> Action | None:
    what = declared_for(entity_type, action)
    return what.action if what else None
