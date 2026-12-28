"""The stocktake's counting rules (inventory/stocktake/tally.py), row by row of the design's tables."""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.activities.general.modules.inventory.stocktake import tally as t

D = Decimal
START = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
MOUSE, CABLE = uuid.uuid4(), uuid.uuid4()
MONA, AHMED = uuid.uuid4(), uuid.uuid4()


def entry(op, qty, minute, *, product=MOUSE, user=MONA, round=0):
    return t.Entry(uuid.uuid4(), product, user, op, D(str(qty)), round, START + timedelta(minutes=minute))


def counted(*entries, rounds=None):
    return t.tally(entries, rounds)[MOUSE]


def review(count, *, first, balance, moved=0, between=False):
    return t.line(count, first=first, balance=D(str(balance)), moved_since=D(str(moved)), moved_while_counting=between)


def test_each_scan_adds_one():
    c = counted(entry("add", 1, 0), entry("add", 1, 1), entry("add", 1, 2))
    assert c.counted == 3
    assert (c.first_at, c.last_at) == (START, START + timedelta(minutes=2))


def test_a_typed_number_replaces_that_persons_own_total_and_scans_after_it_add():
    assert counted(entry("add", 1, 0), entry("add", 1, 1), entry("set", 10, 2), entry("add", 1, 3)).counted == 11
    # The replaced scans no longer say when the count began.
    assert counted(entry("add", 1, 0), entry("set", 10, 2)).first_at == START + timedelta(minutes=2)


def test_two_peoples_numbers_are_added_and_a_typed_one_leaves_the_others_alone():
    c = counted(entry("set", 5, 0), entry("add", 3, 1, user=AHMED), entry("set", 4, 2))
    assert c.counted == 7 and c.by_person == {MONA: 4, AHMED: 3}


def test_the_order_is_when_they_counted_not_when_it_arrived():
    late_scan, typed = entry("add", 1, 0), entry("set", 10, 5)
    assert counted(typed, late_scan).counted == 10


def test_fractions_and_one_less():
    assert counted(entry("set", "37.5", 0), entry("add", "0.125", 1)).counted == D("37.625")
    assert counted(entry("add", 1, 0), entry("add", -1, 1), entry("add", -1, 2)).counted == 0


def test_a_recount_drops_the_old_round_and_what_still_arrives_from_it():
    old, new, late = entry("set", 9, 0), entry("set", 12, 5, round=1), entry("add", 1, 6, round=0)
    assert counted(old, new, late, rounds={MOUSE: 1}).counted == 12
    # Asked for a recount and nobody has counted it again yet: not counted.
    assert t.tally([old], {MOUSE: 1}) == {}


def test_products_are_apart():
    out = t.tally([entry("add", 1, 0), entry("set", 4, 1, product=CABLE)])
    assert {p: c.counted for p, c in out.items()} == {MOUSE: 1, CABLE: 4}


# ── Counted before: the difference is the one at the moment of counting ──

def test_sold_before_the_count_is_already_out_of_the_expected_number():
    line = review(counted(entry("set", 11, 0)), first=False, balance=15)
    assert (line.expected, line.difference, line.on_hand) == (15, -4, 11)


def test_sold_after_the_count_is_not_a_difference():
    # 11 on record and counted, then 1 sold.
    line = review(counted(entry("set", 11, 0)), first=False, balance=10, moved=-1)
    assert (line.expected, line.difference, line.on_hand) == (11, 0, 10)
    # The same with goods received after it.
    line = review(counted(entry("set", 11, 0)), first=False, balance=31, moved=20)
    assert (line.expected, line.difference, line.on_hand) == (11, 0, 31)


def test_sold_between_two_counts_is_uncertain():
    assert review(counted(entry("set", 14, 0), entry("add", 1, 6)), first=False, balance=16, between=True).uncertain


def test_more_sold_since_than_was_counted_is_uncertain_and_never_a_negative_to_post():
    line = review(counted(entry("set", 2, 0)), first=False, balance=7, moved=-3)
    assert line.on_hand == -1 and line.uncertain


# ── A first count: nothing to compare with ──

def test_a_first_count_has_no_expected_number_and_no_difference():
    line = review(counted(entry("set", 11, 0)), first=True, balance=0)
    assert line.expected is None and line.difference is None and line.on_hand == 11 and not line.uncertain


def test_count_11_for_the_first_time_then_sell_1_gives_10():
    # A sale of a product not counted yet leaves the balance at 0, so balance + difference would give 11.
    assert review(counted(entry("set", 11, 0)), first=True, balance=0, moved=-1).on_hand == 10


def test_a_slip_of_the_finger_is_asked_about():
    tallies = t.tally([entry("set", q, i, product=uuid.uuid4()) for i, q in enumerate([3, 8, 9, 12, 120])]).values()
    middle = t.middle_count(tallies)
    assert middle == 9
    assert t.looks_like_a_slip(D(120), middle, True) and not t.looks_like_a_slip(D(12), middle, True)
    assert not t.looks_like_a_slip(D(120), D(40), True), "a shop of screws counts in hundreds"
    assert t.looks_like_a_slip(D("2.5"), middle, True) and not t.looks_like_a_slip(D("2.5"), middle, False)
    assert t.middle_count([]) == 0


def test_a_later_count_is_held_against_what_was_expected():
    def asked(counted, expected, middle=100):
        return t.looks_like_a_slip(D(counted), D(middle), True, D(expected))

    assert asked(110, 9) and asked(11, 110), "a digit too many, a digit too few"
    assert not asked(89, 9) and not asked(9, 1), "a real difference is only a difference"
    assert not asked(0, 50), "none left is an answer"
    assert asked(120, 0, middle=9) and not asked(20, 0, middle=9), "nothing expected: as a first count"
