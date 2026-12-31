"""What a stocktake's entries add up to. No database here: the rules, on plain values.

- Each scan adds; a typed number replaces what that same person had for the product, as far as the phone it
  was typed on knew: what the person counted on another phone meanwhile, unknown to this one, is added.
  Two people's numbers are added together.
- A recount starts a new round: older entries stay in the record and count for nothing.
- A product never counted in the branch has nothing to compare with: no expected number, no difference.
"""
import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from statistics import median_low

ADD, SET = "add", "set"
KEEP, SKIP, NONE_LEFT = "keep", "skip", "none"
GONE_FOR_SURE = "gone"  # none left, said of that product while a phone hadn't finished
ZERO = Decimal(0)
# A first count has no expected number to catch a slip of the finger: from here up, and this many
# times the stocktake's middle count, the owner is asked.
LARGE, TIMES_THE_MIDDLE = Decimal(100), 10
A_DIGIT = 10


@dataclass(frozen=True)
class Entry:
    id: uuid.UUID
    product_id: uuid.UUID
    user_id: uuid.UUID
    op: str
    qty: Decimal
    round: int
    counted_at: datetime
    device_id: uuid.UUID | None = None
    elsewhere: Decimal | None = None  # of a typed number: what the person's other phones showed
    counted_from: datetime | None = None  # the earliest it can have been, when that isn't known (clock.py)
    received_at: datetime | None = None


@dataclass(frozen=True)
class Tally:
    product_id: uuid.UUID
    counted: Decimal
    by_person: dict[uuid.UUID, Decimal]
    first_at: datetime  # the earliest it can have been
    last_at: datetime
    by_device: dict[tuple[uuid.UUID, uuid.UUID | None], Decimal]  # as each phone has it; below nothing when it took some back
    # Where it was counted apart: a person and a phone, or a person alone when one of their phones showed what
    # the others had and its typed number took it in.
    parts: tuple[tuple[uuid.UUID, uuid.UUID | None, Decimal], ...] = ()

    def elsewhere(self, user_id: uuid.UUID, device_id: uuid.UUID | None) -> Decimal:
        """What a person counted on phones other than this one."""
        return sum((q for (u, d), q in self.by_device.items() if u == user_id and d != device_id), ZERO)


def tally(entries: Iterable[Entry], rounds: dict[uuid.UUID, int] | None = None) -> dict[uuid.UUID, Tally]:
    """Each product's count, from its current round (`rounds`; 0 when left out)."""
    rounds = rounds or {}
    kept: dict[tuple[uuid.UUID, uuid.UUID], dict[uuid.UUID | None, list[Entry]]] = defaultdict(dict)
    for e in sorted(entries, key=lambda e: (e.counted_at, e.id)):
        if e.round != rounds.get(e.product_id, 0):
            continue
        phones = kept[e.product_id, e.user_id]
        if e.op == SET:
            if e.elsewhere is None:  # from a page that didn't know of other phones: it replaces all of the person's
                phones.clear()
            phones[e.device_id] = []
        phones.setdefault(e.device_id, []).append(e)
    people: dict[uuid.UUID, dict[uuid.UUID, dict[uuid.UUID | None, list[Entry]]]] = defaultdict(dict)
    for (product_id, user_id), theirs in kept.items():
        people[product_id][user_id] = theirs
    out = {}
    for product_id, by in people.items():
        kept_here = [e for phones in by.values() for theirs in phones.values() for e in theirs]
        phones = {(u, d): sum((e.qty - (e.elsewhere or ZERO) for e in theirs), ZERO) for u, their in by.items() for d, theirs in their.items()}
        # One less than was scanned can't take a person below nothing.
        totals = {u: max(ZERO, sum((q for (who, _), q in phones.items() if who == u), ZERO)) for u in by}
        out[product_id] = Tally(product_id, sum(totals.values(), ZERO), totals, min(e.counted_from or e.counted_at for e in kept_here),
                                max(e.counted_at for e in kept_here), phones, _parts(by, phones, totals))
    return out


def _parts(by: dict, phones: dict, totals: dict) -> tuple:
    out = []
    for u, their in by.items():
        mine = {d: phones[u, d] for d in their}
        took_in = any(e.elsewhere and e.elsewhere >= sum(q for other, q in mine.items() if other != d) for d, es in their.items() for e in es)
        apart = [(u, d, q) for d, q in mine.items() if q > 0]
        out += apart if len(apart) > 1 and not took_in else [(u, None, totals[u])] if totals[u] > 0 else []
    return tuple(out)


@dataclass(frozen=True)
class Line:
    """One product in the review. `expected` and `difference` are None on a first count."""

    tally: Tally
    first: bool
    expected: Decimal | None
    difference: Decimal | None
    on_hand: Decimal  # what the branch has now, and what the approval posts
    sold_while_counting: bool

    @property
    def uncertain(self) -> bool:
        """Something left between two counts of it, or more left since than was counted."""
        return self.sold_while_counting or self.on_hand < 0


def line(counted: Tally, *, first: bool, balance: Decimal, moved_since: Decimal, moved_while_counting: bool) -> Line:
    """`balance` is the branch's balance now and `moved_since` what came in less what went out after the
    last count of the product (counting.moved_since). On hand is what was counted plus that. It is never
    the balance plus the difference: a sale of a product not counted yet leaves its balance unchanged."""
    expected = None if first else balance - moved_since
    return Line(counted, first, expected, None if expected is None else counted.counted - expected,
                counted.counted + moved_since, moved_while_counting)


def looks_like_a_slip(counted: Decimal, middle: Decimal, sold_by_the_piece: bool, expected: Decimal | None = None) -> bool:
    """`expected` when the product was counted before: a digit too many or too few makes the count ten
    times what was expected, or a tenth of it. A typed 0 is an answer, not a slip."""
    if sold_by_the_piece and counted != counted.to_integral_value():
        return True
    if expected is not None and expected > 0:
        low, high = sorted((counted, expected))
        return low > 0 and high >= A_DIGIT * low and high - low >= A_DIGIT
    return counted >= LARGE and counted > TIMES_THE_MIDDLE * middle


def middle_count(tallies: Iterable[Tally]) -> Decimal:
    counts = [t.counted for t in tallies]
    return median_low(counts) if counts else ZERO
