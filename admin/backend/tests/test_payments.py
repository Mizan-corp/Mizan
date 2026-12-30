"""Recording a payment a shop made by agreement (InstaPay, wallet, transfer, cash), and undoing it.

It must act exactly like an online payment: the same invoice, the same end date, the same reminders and
read-only state. "The clock moves" by moving the workspace's own dates back (`_days_pass`), so Python's
clock, the database's and every rule that reads either agree."""
import asyncio
import os
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text

from admin_api.routers import session as session_routes
from app.db.base import AsyncSessionLocal
from app.platform.automation_worker.runner import enforce_subscription_expiry
from app.platform.auth.models.owner import OwnerAccount
from app.platform.billing.models import BillingInvoice
from app.platform.billing.owner_emails import billing_reminders
from app.platform.billing.plans import PLANS_CONFIG
from app.platform.billing.services import payments
from app.platform.billing.services.plan_gating import check_tenant_active_and_writable
from app.platform.billing.services.subscriptions import activate_invoice, apply_due_plan_changes, new_invoice, new_ref, revenue_breakdown
from app.platform.notifications import service as mail
from app.platform.tenancy import clock
from app.platform.tenancy.models import Tenant
from main import app
from tests.sessions import fresh_code, two_step_key
from tests.test_admin_session import PASSWORD, client, person, sign_in
from tests.test_admin_two_step import audit, forget_failures, login, writes_of

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
STARTER, PRO = PLANS_CONFIG["starter"]["price_monthly_egp"], PLANS_CONFIG["pro"]["price_monthly_egp"]


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    app.dependency_overrides[session_routes.login_limiter] = lambda: None
    yield
    app.dependency_overrides.pop(session_routes.login_limiter, None)
    await engine.dispose()


@pytest.fixture()
def inbox(monkeypatch) -> list[dict]:
    sent: list[dict] = []

    async def fake_send(to_email, subject, html_content, attachments=None, text=None, reply_to=None):
        sent.append({"to": to_email, "subject": subject, "text": text, "attachments": attachments or []})
        return {"ok": True, "provider": "test"}

    monkeypatch.setattr(mail, "send_email", fake_send)
    monkeypatch.setattr(mail, "email_enabled", lambda: True)
    return sent


async def _shop(**columns) -> tuple[uuid.UUID, str]:
    """A cloud workspace on its trial (3 days left), and its owner's verified address."""
    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        owner = OwnerAccount(id=uuid.uuid4(), login=f"pay-{tag}", full_name="مالك المحل", password_hash="x",
                             email=f"pay-{tag}@example.com", email_verified_at=datetime.now(UTC))
        db.add(owner)
        await db.flush()
        t = Tenant(id=uuid.uuid4(), name=f"محل {tag}", slug=f"pay-{tag}", owner_account_id=owner.id, deployment_mode="cloud_saas",
                   **{"plan": "trial", "status": "active", "trial_ends_at": datetime.now(UTC) + timedelta(days=3), **columns})
        db.add(t)
        await db.commit()
        return t.id, owner.email


async def _tenant(tid) -> Tenant:
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        return await db.get(Tenant, tid)


async def _invoices(tid) -> list[BillingInvoice]:
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        return list(await db.scalars(select(BillingInvoice).where(BillingInvoice.tenant_id == tid).order_by(BillingInvoice.created_at)))


async def _days_pass(tid, days: float) -> None:
    """The clock moves on `days` for this workspace: every date of its subscription is that much further back."""
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        p = {"t": tid, "d": days}
        await db.execute(text("UPDATE tenants SET paid_until = paid_until - make_interval(secs => CAST(:d AS double precision) * 86400), "
                              "trial_ends_at = trial_ends_at - make_interval(secs => CAST(:d AS double precision) * 86400) WHERE id = :t"), p)
        await db.execute(text("UPDATE tenant_billing_invoices SET period_start = period_start - make_interval(secs => CAST(:d AS double precision) * 86400), "
                              "period_end = period_end - make_interval(secs => CAST(:d AS double precision) * 86400), paid_at = paid_at - make_interval(secs => CAST(:d AS double precision) * 86400), "
                              "created_at = created_at - make_interval(secs => CAST(:d AS double precision) * 86400) WHERE tenant_id = :t"), p)
        await db.commit()


async def _nightly() -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await enforce_subscription_expiry(db)
        await billing_reminders(db)


async def _can_write(tid) -> bool:
    async with AsyncSessionLocal() as db:
        try:
            await check_tenant_active_and_writable(db, tid)
            return True
        except HTTPException as e:
            assert e.status_code == 403
            return False


def _days_from_now(moment: datetime) -> int:
    return round((moment - datetime.now(UTC)).total_seconds() / 86400)


def _last_second(day: date) -> datetime:
    return clock.day_start(day + timedelta(days=1)) - timedelta(seconds=1)


class Admin:
    async def start(self, c) -> "Admin":
        self.c, self.user = c, await person(staff=True)
        self.h = writes_of(await login(c, self.user))
        return self

    async def pay(self, tid, expect=201, **body):
        given = {"key": str(uuid.uuid4()), "plan": "starter", "months": 1, "amount_egp": STARTER, "method": "instapay",
                 "reference": f"IP-{uuid.uuid4().hex[:8]}", "received_on": clock.today().isoformat(), "password": PASSWORD, **body}
        r = await self.c.post(f"/admoon/tenants/{tid}/payments", headers=self.h, json={k: v for k, v in given.items() if v is not ...})
        assert r.status_code == expect, r.text
        return r.json()

    async def void(self, ref, expect=200, **body):
        r = await self.c.post(f"/admoon/billing/invoices/{ref}/void", headers=self.h, json={"reason": "سُجّلت بالخطأ", "password": PASSWORD, **body})
        assert r.status_code == expect, r.text
        return r.json()

    async def plan(self, tid, expect=200, **body):
        r = await self.c.post(f"/admoon/tenants/{tid}/plan", headers=self.h, json=body)
        assert r.status_code == expect, r.text
        return r.json()


# ── Recording ────────────────────────────────────────────────────────────────────────────────────

async def test_a_payment_makes_the_invoice_an_online_payment_makes(inbox):
    """Side by side with the online path: the same plan, dates, limits, status and invoice."""
    (tid, address), (online, _) = await _shop(), await _shop()
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        inv = await new_invoice(db, await db.get(Tenant, online), plan="pro", cycle="monthly", method="paymob")
        await activate_invoice(db, inv, reference="paymob:1")
        await db.commit()
    async with client() as c:
        admin = await Admin().start(c)
        out = await admin.pay(tid, plan="pro", amount_egp=PRO, reference="IP-778812", note="اتفقنا على واتساب")
    (mine,), (theirs,) = await _invoices(tid), await _invoices(online)
    for field in ("plan", "billing_cycle", "months", "amount_egp", "status", "items"):
        assert getattr(mine, field) == getattr(theirs, field), field
    assert _days_from_now(mine.period_end) == _days_from_now(theirs.period_end) == 30
    a, b = await _tenant(tid), await _tenant(online)
    for field in ("plan", "status", "trial_ends_at", "limits"):
        assert getattr(a, field) == getattr(b, field), field
    assert a.paid_until == mine.period_end and a.trial_ends_at is None and a.plan == "pro"
    assert (mine.payment_method, mine.payment_gateway_ref, mine.notes) == ("instapay", "IP-778812", "اتفقنا على واتساب")
    # The owner gets the receipt by email.
    assert out["receipt_emailed"] is True
    (message,) = [m for m in inbox if m["to"] == address]
    assert out["ref"] in message["subject"] and len(message["attachments"]) == 1
    assert f"مقابل: {PLANS_CONFIG['pro']['name']}\nالفترة: {clock.today()} → {clock.today() + timedelta(days=30)}\n" in message["text"]
    (entry,) = await audit(admin.user, "payment_recorded")
    assert (entry["invoice"], entry["amount_egp"], entry["method"], entry["reference"], entry["confirmed_with"]) == (
        out["ref"], PRO, "instapay", "IP-778812", "password")


async def test_the_quote_is_the_plans_files_price():
    tid, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)

        async def quote(expect=200, **q):
            r = await c.get(f"/admoon/tenants/{tid}/payment-quote", headers=admin.h, params=q)
            assert r.status_code == expect, r.text
            return r.json()

        prices = {m: (await quote(plan="starter", months=m))["list_price_egp"] for m in (1, 3, 12, 14)}
        assert prices == {1: STARTER, 3: STARTER * 3, 12: STARTER * 10, 14: STARTER * 12}
        assert (await quote(plan="pro", months=12))["list_price_egp"] == PRO * 10
        big = await quote(plan="enterprise")
        assert big["list_price_egp"] is None and big["kind"] == "new"          # by agreement: typed
        assert big["setup"]["price_egp"] == 1500 and big["setup"]["already"] is False
        assert set(await quote()) == {"setup"}                                 # setup alone has no plan to price
        await quote(plan="trial", expect=422)
        await quote(plan="starter", months=0, expect=422)


async def test_setup_is_on_the_invoice_and_buys_no_time():
    tid, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        out = await admin.pay(tid, setup={"amount_egp": 1500})
        assert out["amount_egp"] == STARTER + 1500 and out["items"] == [{"key": "setup", "amount_egp": 1500.0, "reason": None}]
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            # An upgrade credits the plan's price for the unused time, never the setup fee.
            q = await payments.quote(db, await db.get(Tenant, tid), plan="pro", months=1)
            assert q["kind"] == "upgrade" and STARTER - 1 <= q["credit_egp"] <= STARTER
            assert (await payments.setup_state(db, tid))["already"] is True
        await _nightly()
        assert _days_from_now((await _tenant(tid)).paid_until) == 30


async def test_free_setup_needs_a_reason_and_counts_toward_the_launch_offer():
    tid, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            before = (await payments.setup_state(db, tid))["free_used"]
        await admin.pay(tid, setup={"amount_egp": 0, "reason": "  "}, expect=422)
        await admin.pay(tid, setup={"amount_egp": 0, "reason": "من أول 5 محلات"})
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            assert (await payments.setup_state(db, tid))["free_used"] == before + 1
    assert (await audit(admin.user, "payment_recorded"))[-1]["setup_reason"] == "من أول 5 محلات"


async def test_setup_paid_alone_leaves_the_trial_as_it_is(inbox):
    tid, address = await _shop()
    before = await _tenant(tid)
    async with client() as c:
        admin = await Admin().start(c)
        out = await admin.pay(tid, plan=..., months=..., amount_egp=..., setup={"amount_egp": 1500}, method="cash", reference=...)
    after = await _tenant(tid)
    assert (after.plan, after.trial_ends_at, after.paid_until) == (before.plan, before.trial_ends_at, None)
    assert (out["months"], out["period_end"], out["amount_egp"]) == (0, None, 1500)
    (message,) = [m for m in inbox if m["to"] == address]
    assert "مقابل: تجهيز ميزان على يد فريقنا: 1,500.00 ج.م" in message["text"]
    assert "باقة" not in message["text"] and "الفترة" not in message["text"]  # it bought neither


async def test_what_is_refused():
    tid, _ = await _shop()
    other, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        tomorrow, long_ago = (clock.today() + timedelta(days=d) for d in (1, -91))
        for wrong in ({"plan": "trial"}, {"plan": "gold"}, {"months": 0}, {"months": 37}, {"amount_egp": 0}, {"amount_egp": -5},
                      {"method": "cheque"}, {"reference": " "}, {"received_on": tomorrow.isoformat()}, {"received_on": long_ago.isoformat()},
                      {"plan": ..., "months": ..., "amount_egp": 449}):
            await admin.pay(tid, expect=422, **wrong)
        assert await _invoices(tid) == [] and (await _tenant(tid)).plan == "trial"
        # One transfer is one payment, whichever workspace it is typed on.
        ref = (await admin.pay(tid, reference="FT-100"))["ref"]
        assert ref in (await admin.pay(other, reference="ft-100", expect=409))["detail"]
        # A suspended workspace isn't reopened by money.
        async with AsyncSessionLocal() as db:
            await db.execute(text("UPDATE tenants SET status = 'suspended' WHERE id = :t"), {"t": other})
            await db.commit()
        await admin.pay(other, expect=409)
        assert (await _tenant(other)).status == "suspended" and await _invoices(other) == []


async def test_pressing_twice_records_once(inbox):
    tid, address = await _shop()
    key = str(uuid.uuid4())
    async with client() as c:
        admin = await Admin().start(c)
        body = {"key": key, "reference": "IP-TWICE"}
        first, second = await asyncio.gather(admin.pay(tid, **body), admin.pay(tid, **body))
        assert first["ref"] == second["ref"]
        other, _ = await _shop()
        await admin.pay(other, key=key, reference="IP-OTHER", expect=409)
    assert len(await _invoices(tid)) == 1 and _days_from_now((await _tenant(tid)).paid_until) == 30
    assert len([m for m in inbox if m["to"] == address]) == 1 and len(await audit(admin.user, "payment_recorded")) == 1


@pytest.mark.parametrize("on", [False, True])
async def test_recording_and_voiding_take_the_admins_own_proof(on):
    tid, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        if on:
            await two_step_key(admin.user)
            headers, csrf = await sign_in(c, admin.user)
            admin.h = {**headers, "X-CSRF-Token": csrf}

        async def right():
            return {"password": ..., "code": await fresh_code(admin.user)} if on else {"password": PASSWORD}

        await admin.pay(tid, password=..., expect=428)
        if on:
            await admin.pay(tid, expect=428)  # the password isn't enough
        else:
            await admin.pay(tid, password="not-it", expect=400)
        assert await _invoices(tid) == []
        ref = (await admin.pay(tid, **await right()))["ref"]
        r = await c.post(f"/admoon/billing/invoices/{ref}/void", headers=admin.h, json={"reason": "خطأ"})
        assert r.status_code == 428 and (await _tenant(tid)).plan == "starter"
        no_csrf = {k: v for k, v in admin.h.items() if k != "X-CSRF-Token"}
        assert (await c.post(f"/admoon/tenants/{tid}/payments", headers=no_csrf, json={})).status_code == 403
    await forget_failures(admin.user)


# ── The dates ────────────────────────────────────────────────────────────────────────────────────

async def test_a_payment_runs_from_the_later_of_today_and_the_current_end():
    tid, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        await admin.pay(tid)
        await _days_pass(tid, 20)
        end = (await _tenant(tid)).paid_until
        renewed = await admin.pay(tid, months=12, amount_egp=STARTER * 10)      # 10 days early: nothing lost
        assert datetime.fromisoformat(renewed["period_start"]) == end
        assert _days_from_now((await _tenant(tid)).paid_until) == 10 + 365
        await _days_pass(tid, 400)                                              # 25 days late: from today
        late = await admin.pay(tid, received_on=(clock.today() - timedelta(days=2)).isoformat())
        assert _days_from_now(datetime.fromisoformat(late["period_start"])) == 0
        assert _days_from_now((await _tenant(tid)).paid_until) == 30
        paid_at = (await _invoices(tid))[-1].paid_at
        assert clock.local_date(paid_at) == clock.today() - timedelta(days=2)   # the receipt's day is the money's


async def test_a_bigger_plan_starts_now_and_a_smaller_one_when_the_paid_time_ends():
    tid, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        await admin.pay(tid, plan="pro", amount_egp=PRO)
        await admin.pay(tid, plan="starter")
        t = await _tenant(tid)
        assert t.plan == "pro" and _days_from_now(t.paid_until) == 60
        await _days_pass(tid, 31)
        await _nightly()
        t = await _tenant(tid)
        assert (t.plan, t.status, t.limits["max_users"]) == ("starter", "active", PLANS_CONFIG["starter"]["max_users"])
        big = await admin.pay(tid, plan="enterprise", months=6, amount_egp=12000)
        t = await _tenant(tid)
        assert t.plan == "enterprise" and big["period_end"] and _days_from_now(t.paid_until) == 182 + int(STARTER * 29 / 30 // (12000 / 182))


async def test_a_full_cycle_with_the_clock_moving(inbox):
    """Trial, a month paid by InstaPay, the reminder, the end, read-only, a late renewal: as for an online payment."""
    tid, address = await _shop()

    def mine() -> list[str]:
        return [m["subject"] for m in inbox if m["to"] == address]

    async with client() as c:
        admin = await Admin().start(c)

        async def due() -> tuple:
            attention = (await c.get("/admoon/overview", headers=admin.h)).json()["attention"]
            return next((x["kind"], x["days"]) for x in attention if x.get("tenant_id") == str(tid))

        await admin.pay(tid)
        assert await _can_write(tid) and len(mine()) == 1                       # the receipt
        await _days_pass(tid, 20)
        await _nightly()
        assert len(mine()) == 1 and await _can_write(tid)                       # 10 days left: nothing yet
        await _days_pass(tid, 4)
        await _nightly()
        await _nightly()
        assert len(mine()) == 2                                                 # 6 days left: one reminder
        assert (await _tenant(tid)).status == "active" and await _can_write(tid)
        listed = (await c.get("/admoon/overview", headers=admin.h)).json()
        assert str(tid) in str(listed)                                          # the team sees it is due too
        await _days_pass(tid, 5.9)
        assert await _can_write(tid)                                            # until the last hour
        assert await due() == ("paid_ending", 1)                                # its last day, not day 0
        await _days_pass(tid, 0.2)
        assert not await _can_write(tid)                                        # read-only from the end itself,
        assert await due() == ("paid_ended", 0)
        await _nightly()
        await _nightly()
        assert (await _tenant(tid)).status == "expired" and len(mine()) == 3    # told once
        await _days_pass(tid, 12)
        await admin.pay(tid, months=3, amount_egp=STARTER * 3, method="cash", reference=...)
        t = await _tenant(tid)
        assert (t.status, _days_from_now(t.paid_until)) == ("active", 91) and await _can_write(tid)
        await _nightly()
        assert (await _tenant(tid)).status == "active" and len(mine()) == 4     # the second receipt, no more reminders


async def test_monthly_revenue_counts_the_months_and_not_the_setup():
    async def mrr() -> dict:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            return await revenue_breakdown(db)

    (a, _), (b, _) = await _shop(), await _shop()
    before = await mrr()
    async with client() as c:
        admin = await Admin().start(c)
        await admin.pay(a, months=6, amount_egp=2400, setup={"amount_egp": 1500})
        await admin.plan(b, plan="pro", until=(clock.today() + timedelta(days=30)).isoformat(), reason="صديق")
        after = await mrr()
        assert round(after["mrr_egp"] - before["mrr_egp"], 2) == 400.0
        assert (after["paying"] - before["paying"], after["complimentary"] - before["complimentary"]) == (1, 1)
        # A free bigger plan on top of a paid one: still a paying shop. A plan paid ahead doesn't count twice.
        await admin.plan(a, plan="pro", until=(clock.today() + timedelta(days=14)).isoformat(), reason="يجرّب الفروع")
        assert await mrr() == after
        await admin.pay(a, plan="starter", months=12, amount_egp=STARTER * 10)
        assert await mrr() == after


# ── Voiding ──────────────────────────────────────────────────────────────────────────────────────

async def test_voiding_puts_the_workspace_back_as_it_was():
    tid, _ = await _shop()
    trial = await _tenant(tid)
    async with client() as c:
        admin = await Admin().start(c)
        ref = (await admin.pay(tid, reference="IP-WRONG", setup={"amount_egp": 1500}))["ref"]
        await admin.void(ref, reason="    ", expect=422)
        await admin.void(ref)
        t = await _tenant(tid)
        assert (t.plan, t.status, t.trial_ends_at, t.paid_until, t.limits) == ("trial", "active", trial.trial_ends_at, None, trial.limits)
        (inv,) = await _invoices(tid)
        assert (inv.status, inv.void_reason) == ("void", "سُجّلت بالخطأ") and inv.voided_at and inv.amount_egp == STARTER + 1500
        await admin.void(ref, expect=409)
        assert (await c.get(f"/admoon/billing/invoices/{ref}/receipt.pdf", headers=admin.h)).status_code == 409
        # The reference is free again, for the right workspace.
        right, _ = await _shop()
        await admin.pay(right, reference="IP-WRONG")
        (entry,) = await audit(admin.user, "payment_voided")
        assert (entry["invoice"], entry["reason"], entry["confirmed_with"]) == (ref, "سُجّلت بالخطأ", "password")


async def test_voiding_an_upgrade_gives_the_old_plan_its_days_back():
    tid, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        first = (await admin.pay(tid))["ref"]
        before = await _tenant(tid)
        second = (await admin.pay(tid, plan="pro", amount_egp=PRO))["ref"]
        assert _days_from_now((await _tenant(tid)).paid_until) > 30
        assert second in (await admin.void(first, expect=409))["detail"]         # the last one first
        await admin.void(second)
        t = await _tenant(tid)
        assert (t.plan, t.paid_until) == ("starter", before.paid_until)
        assert (await _invoices(tid))[0].period_end == before.paid_until
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await apply_due_plan_changes(db)
        assert (await _tenant(tid)).plan == "starter"
        await admin.void(first)
        assert (await _tenant(tid)).plan == "trial"


async def test_voiding_after_the_trial_ended_leaves_it_read_only():
    tid, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        ref = (await admin.pay(tid))["ref"]
        await _days_pass(tid, 10)
        async with AsyncSessionLocal() as db:  # what the undo holds moves with the clock too
            await db.execute(text("UPDATE tenant_billing_invoices SET undo = jsonb_set(undo, '{trial_ends_at}', "
                                  "to_jsonb((now() - interval '7 days')::timestamptz)) WHERE invoice_ref = :r"), {"r": ref})
            await db.commit()
        await admin.void(ref)
        assert not await _can_write(tid)
        # A suspension made meanwhile stays.
    other, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        ref = (await admin.pay(other))["ref"]
        async with AsyncSessionLocal() as db:
            await db.execute(text("UPDATE tenants SET status = 'suspended' WHERE id = :t"), {"t": other})
            await db.commit()
        await admin.void(ref)
        assert (await _tenant(other)).status == "suspended"


async def test_an_online_payment_is_refunded_at_paymob_not_voided():
    tid, _ = await _shop()
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        inv = await new_invoice(db, await db.get(Tenant, tid), plan="starter", cycle="monthly", method="paymob")
        await activate_invoice(db, inv, reference="paymob:55")
        await db.commit()
        ref = inv.invoice_ref
    async with client() as c:
        admin = await Admin().start(c)
        assert "Paymob" in (await admin.void(ref, expect=409))["detail"]
        assert (await _tenant(tid)).plan == "starter"


# ── A plan without a payment ─────────────────────────────────────────────────────────────────────

async def test_a_plan_without_a_payment_needs_an_end_and_a_reason():
    tid, address = await _shop()
    until = clock.today() + timedelta(days=40)
    async with client() as c:
        admin = await Admin().start(c)
        await admin.plan(tid, plan="pro", reason="صديق", expect=422)
        await admin.plan(tid, plan="pro", until=until.isoformat(), expect=422)
        for wrong in (clock.today(), clock.today() + timedelta(days=800)):
            await admin.plan(tid, plan="pro", until=wrong.isoformat(), reason="صديق", expect=422)
        assert (await _tenant(tid)).plan == "trial"
        await admin.plan(tid, plan="pro", until=until.isoformat(), reason="صديق")
        t = await _tenant(tid)
        assert (t.plan, t.status, t.trial_ends_at) == ("pro", "active", None)
        assert t.paid_until == _last_second(until)                              # the whole day, and it prints as that day
        (entry,) = await audit(admin.user, "tenant_plan_updated")
        assert (entry["until"], entry["reason"]) == (until.isoformat(), "صديق")
        # It ends like any paid period: read-only, and marked.
        await _days_pass(tid, 42)
        assert not await _can_write(tid)
        await _nightly()
        assert (await _tenant(tid)).status == "expired"
        await admin.plan(tid, plan="trial", trial_days=5)
        t = await _tenant(tid)
        assert (t.plan, t.status, t.paid_until, _days_from_now(t.trial_ends_at)) == ("trial", "active", None, 5) and await _can_write(tid)


async def test_a_payment_made_during_a_free_period_starts_where_it_ends():
    tid, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        await admin.plan(tid, plan="starter", until=(clock.today() + timedelta(days=9)).isoformat(), reason="تعويض")
        free_end = (await _tenant(tid)).paid_until
        out = await admin.pay(tid)
        assert datetime.fromisoformat(out["period_start"]) == free_end
        assert (await _tenant(tid)).paid_until == free_end + timedelta(days=30)
        # Changing a free period's end replaces it.
    other, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        for days in (60, 10):
            await admin.plan(other, plan="pro", until=(clock.today() + timedelta(days=days)).isoformat(), reason="تجربة أطول")
        assert clock.local_date((await _tenant(other)).paid_until) == clock.today() + timedelta(days=10)


async def test_a_free_bigger_plan_gives_the_paid_one_back_when_it_ends():
    tid, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        await admin.pay(tid, months=3, amount_egp=STARTER * 3)
        paid_end = (await _tenant(tid)).paid_until
        await admin.plan(tid, plan="pro", until=(clock.today() + timedelta(days=14)).isoformat(), reason="يجرّب الفروع")
        t = await _tenant(tid)
        assert (t.plan, t.paid_until) == ("pro", paid_end)
        await _nightly()
        assert (await _tenant(tid)).plan == "pro"                               # the night used to take it back
        await _days_pass(tid, 16)
        await _nightly()
        t = await _tenant(tid)
        assert (t.plan, t.status) == ("starter", "active") and await _can_write(tid)
        # What was paid for isn't taken away by a free plan, or by a trial.
        await admin.plan(tid, plan="starter", until=(clock.today() + timedelta(days=5)).isoformat(), reason="x y", expect=409)
        await admin.plan(tid, plan="trial", expect=409)
        assert (await _tenant(tid)).plan == "starter"


async def test_a_workspace_created_on_a_paid_plan_needs_an_end():
    tag = uuid.uuid4().hex[:8]
    body = {"company_name": f"New {tag}", "plan": "pro", "owner_full_name": "Owner", "owner_username": f"new-{tag}", "owner_password": "Pass12345!"}
    async with client() as c:
        admin = await Admin().start(c)
        assert (await c.post("/admoon/tenants", headers=admin.h, json=body)).status_code == 422
        until = clock.today() + timedelta(days=30)
        r = await c.post("/admoon/tenants", headers=admin.h, json={**body, "until": until.isoformat()})
        assert r.status_code == 201, r.text
        t = await _tenant(uuid.UUID(r.json()["id"]))
        assert t.plan == "pro" and t.paid_until == _last_second(until) and t.trial_ends_at is None


async def test_the_panel_lists_what_can_be_voided_and_what_it_goes_back_to():
    tid, _ = await _shop()
    async with client() as c:
        admin = await Admin().start(c)
        ref = (await admin.pay(tid, setup={"amount_egp": 0, "reason": "من أول 5 محلات"}))["ref"]
        detail = (await c.get(f"/admoon/tenants/{tid}", headers=admin.h)).json()
        (row,) = detail["invoices"]
        assert (row["ref"], row["cant_void"], row["back_to"]["plan"], row["months"]) == (ref, None, "trial", 1)
        assert detail["workspace"]["paid_until"] == row["period_end"]
        listed = (await c.get("/admoon/billing", headers=admin.h)).json()["invoices"]
        assert next(i for i in listed if i["ref"] == ref)["tenant_id"] == str(tid)

        async def reasons() -> list[str | None]:
            return [i["cant_void"] for i in (await c.get(f"/admoon/tenants/{tid}", headers=admin.h)).json()["invoices"]]

        second = (await admin.pay(tid))["ref"]                                  # newest first, and only that one
        assert await reasons() == [None, f"Void {second} first: it came after this one"]
        await admin.pay(tid, plan=..., months=..., amount_egp=..., setup={"amount_egp": 1500})
        assert (await reasons())[:2] == [None, None]                            # setup alone hangs on nothing
        async with AsyncSessionLocal() as db:                                   # from before v183: nothing to go back to
            await db.execute(text("UPDATE tenant_billing_invoices SET undo = NULL, months = NULL WHERE invoice_ref = :r"), {"r": second})
            await db.commit()
        assert (await reasons())[1] == "Recorded before payments could be voided"
        assert "before payments could be voided" in (await admin.void(second, expect=409))["detail"]


async def test_the_month_and_the_week_begin_at_midnight_in_cairo():
    """What was paid, and who signed up, in the first two hours of a month or a week is of that month and that week."""
    today = clock.today()
    month, week = clock.day_start(today.replace(day=1)), clock.day_start(today - timedelta(days=today.weekday()))
    async with client() as c:
        admin = await Admin().start(c)

        async def shown() -> tuple:
            billing = (await c.get("/admoon/billing", headers=admin.h)).json()["summary"]["collected_this_month_egp"]
            signups = (await c.get("/admoon/overview", headers=admin.h)).json()["signups"]
            assert signups[-1]["week"] == (today - timedelta(days=today.weekday())).isoformat() and len(signups) == 12
            return billing, signups[-1]["count"], signups[-2]["count"]

        async def at(ref, tid, paid, made):
            async with AsyncSessionLocal() as db:
                await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
                await db.execute(text("UPDATE tenant_billing_invoices SET paid_at = :p WHERE invoice_ref = :r"), {"p": paid, "r": ref})
                await db.execute(text("UPDATE tenants SET created_at = :m WHERE id = :t"), {"m": made, "t": tid})
                await db.commit()

        tid, _ = await _shop()
        ref = (await admin.pay(tid))["ref"]
        half_an_hour = timedelta(minutes=30)
        await at(ref, tid, month - half_an_hour, week - half_an_hour)
        paid, this_week, last_week = await shown()
        await at(ref, tid, month + half_an_hour, week + half_an_hour)
        assert await shown() == (paid + STARTER, this_week + 1, last_week - 1)


def test_an_invoice_number_says_the_month_in_cairo():
    assert new_ref(datetime(2026, 12, 31, 22, 30, tzinfo=UTC)).startswith("INV-202701-")


def test_dates_are_real():
    assert date.fromisoformat(clock.today().isoformat()) == clock.today()
    assert [payments.months_days(m) for m in (1, 2, 3, 6, 12, 24)] == [30, 61, 91, 182, 365, 730]
