import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, isUnreachable } from "@/lib/api";
import {
  alone, isRefusal, newLocalId, type NewSale, NotKept, type QueuedSale, type RecordIo, recordSale, type SendIo, sendSales, whenReleased, withAge, withLocalId,
} from "../offline";
import type { SaleResult } from "../alreadyRecorded";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

describe("offline sale ids (SAL-2)", () => {
  it("makes UUIDs the server accepts", () => {
    const a = newLocalId();
    expect(a).toMatch(UUID);
    expect(newLocalId()).not.toBe(a);
  });

  it("keeps a sale's local_id and gives one to a payload without", () => {
    const kept = withLocalId({ local_id: "11111111-1111-4111-8111-111111111111", items: [] });
    expect(kept.local_id).toBe("11111111-1111-4111-8111-111111111111");
    expect(withLocalId({ items: [] }).local_id).toMatch(UUID);
  });
});

describe("what counts as no connection", () => {
  it("a network failure, a timeout and a gateway's error; never the server's own answer", () => {
    // The bug: api.ts gives a network failure status 0, which the till took for a refusal.
    for (const e of [new ApiError(0, ""), new ApiError(503, ""), new ApiError(522, ""), new TypeError("Failed to fetch")]) {
      expect(isUnreachable(e)).toBe(true);
    }
    for (const status of [400, 401, 403, 404, 409, 422, 429, 500]) expect(isUnreachable(new ApiError(status, ""))).toBe(false);
  });
});

afterEach(() => vi.unstubAllGlobals());

describe("sending the saved sales", () => {
  const sale = (id: string, extra: Partial<QueuedSale> = {}): QueuedSale => ({
    id, savedAt: id, status: "waiting", in_shift: true,
    payload: { local_id: `lid-${id}`, warehouse_id: "w", shift_id: "s1", items: [] }, ...extra,
  });
  /** A server that records by local_id, and the device's queue. */
  function world(sales: QueuedSale[], shift: string | null = "s1") {
    const queue = new Map(sales.map((s) => [s.id, s]));
    const recorded = new Map<string, unknown>();
    const io = {
      post: vi.fn<SendIo["post"]>(async (p) => {
        if (!recorded.has(p.local_id)) recorded.set(p.local_id, p.shift_id);
        return { id: p.local_id, invoice_number: `INV-${[...recorded.keys()].indexOf(p.local_id) + 1}` };
      }),
      currentShift: async () => (shift ? { id: shift } : null),
      planEnded: async () => false,
      get: async (id: string) => queue.get(id),
      change: async (id: string, next: (s: QueuedSale) => QueuedSale | undefined) => {
        const now = queue.has(id) ? next(queue.get(id)!) : undefined;
        if (now) queue.set(id, now); else queue.delete(id);
      },
    } satisfies SendIo;
    return { io, queue, recorded };
  }

  it("says how long ago each was sold", async () => {
    const saved = sale("1", { savedAt: "2026-12-28T10:00:00.000Z" });
    expect(withAge(saved, Date.parse("2026-12-28T11:30:00.500Z"))).toEqual({ ...saved.payload, saved_seconds_ago: 5400 });
    expect(withAge(saved, Date.parse("2026-12-28T09:00:00Z")).saved_seconds_ago).toBe(0); // the clock was set back
  });

  it("keeps a sale the ended plan refuses, to send it after the renewal; any other refusal needs someone", async () => {
    const sales = [sale("1", { unfinished: true }), sale("2")]; // the first one's page went away while it was sent
    const { io, queue } = world(sales);
    io.post.mockImplementationOnce(async () => { throw new ApiError(403, "انتهى الاشتراك"); });
    expect(await sendSales(sales, { ...io, planEnded: async () => true })).toMatchObject({ sent: 1, failed: 0, finished: 0, stopped: null });
    expect(queue.get("1")).toMatchObject({ status: "waiting", needs_renewal: true, unfinished: true, error: "انتهى الاشتراك" });
    expect(queue.has("2")).toBe(false); // the next one may be from before the end
    io.post.mockImplementationOnce(async () => { throw new ApiError(403, "لا صلاحية"); });
    await sendSales([sale("1")], io);
    expect(queue.get("1")).toMatchObject({ status: "failed", needs_renewal: false, error: "لا صلاحية" });
  });

  it("empties the queue in order", async () => {
    const sales = [sale("1"), sale("2")];
    const { io, queue, recorded } = world(sales);
    expect(await sendSales(sales, io)).toMatchObject({ sent: 2, failed: 0, stopped: null });
    expect(queue.size).toBe(0);
    expect([...recorded.keys()]).toEqual(["lid-1", "lid-2"]);
  });

  it("a lost answer keeps the sale, and sending it again records nothing new", async () => {
    const sales = [sale("1")];
    const { io, queue, recorded } = world(sales);
    const real = io.post.getMockImplementation()!;
    io.post.mockImplementationOnce(async (p) => { await real(p); throw new ApiError(0, ""); });
    expect((await sendSales(sales, io)).sent).toBe(0);
    expect(queue.get("1")?.status).toBe("waiting");
    await sendSales([...queue.values()], io);
    expect(queue.size).toBe(0);
    expect(recorded.size).toBe(1);
  });

  it("stops at a lost connection or an ended session, and the rest keep waiting", async () => {
    for (const status of [0, 401, 429, 503]) {
      const sales = [sale("1"), sale("2")];
      const { io, queue } = world(sales);
      io.post.mockRejectedValue(new ApiError(status, "x"));
      expect((await sendSales(sales, io)).sent).toBe(0);
      expect(io.post).toHaveBeenCalledTimes(1);
      expect([...queue.values()].map((s) => s.status)).toEqual(["waiting", "waiting"]);
    }
  });

  it("a refusal stays with its reason and the next sale still goes", async () => {
    const sales = [sale("1"), sale("2")];
    const { io, queue } = world(sales);
    io.post.mockRejectedValueOnce(new ApiError(400, "المخزون غير كافي"));
    expect(await sendSales(sales, io)).toMatchObject({ sent: 1, failed: 1, stopped: null });
    expect(queue.get("1")).toMatchObject({ status: "failed", error: "المخزون غير كافي" });
  });

  it("one the server had already, paid another way, stays for the cashier to see; paid the same, it leaves", async () => {
    const kept = (id: string, pay: object) => sale(id, {
      summary: { total: "45.00", cash: "45.00", customer: null, lines: [] },
      payload: { local_id: `lid-${id}`, warehouse_id: "w", shift_id: "s1", customer_id: null, is_credit: false, payment_method: "cash", wallet_id: null, paid_amount: "50.00",
        items: [{ product_id: "p", qty: "1" }, { product_id: "p", qty: "2.000" }], ...pay } });
    const had = (payments: object[], more = {}) => async () => ({ id: "s", invoice_number: "INV-1", already_recorded: true, customer_id: null, customer_name: null, items: [{ product_id: "p", qty: "2" }, { product_id: "p", qty: "1" }], payments, ...more }) as SaleResult;
    const cash = { method: "cash", amount: "45.00" }, wallet = { method: "wallet", amount: "45.00", wallet_id: "w1", name: "فودافون" };
    for (const [pay, was, more, stays] of [
      [{}, [cash], {}, undefined],
      [{ payment_method: "wallet", wallet_id: "w1" }, [wallet], {}, undefined],
      [{}, [wallet], {}, { paid: [wallet] }],
      [{ payments: [{ method: "cash", amount: "20" }, { method: "wallet", amount: "25", wallet_id: "w1" }] }, [cash], {}, { paid: [cash] }],
      [{}, [cash], { status: "cancelled" }, { gone: "cancelled" }],
    ] as const) {
      const sales = [kept("1", pay)], { io, queue } = world(sales);
      io.post.mockImplementationOnce(had([...was], more));
      expect(await sendSales(sales, io)).toMatchObject({ sent: 1, failed: 0 });
      if (stays) expect(queue.get("1")).toMatchObject({ status: "recorded", recorded: { id: "s", invoice_number: "INV-1", before: stays } });
      else expect(queue.size).toBe(0);
    }
  });

  it("one whose number has another sale stays on the till: it was never recorded", async () => {
    const { io, queue } = world([sale("1")]);
    io.post.mockRejectedValueOnce(new ApiError(409, "اتسجّلت قبل كده", { detail: "اتسجّلت قبل كده", recorded: { id: "s", invoice_number: "INV-1" } }));
    expect(await sendSales([sale("1")], io)).toMatchObject({ sent: 0, failed: 1 });
    expect(queue.get("1")).toMatchObject({ status: "failed", error: "اتسجّلت قبل كده" });
  });

  it("keeps the reason in English too when the server gives it, and only as long as it is the reason", async () => {
    const { io, queue } = world([sale("1")]);
    io.post.mockRejectedValueOnce(new ApiError(400, "تغيّر السعر", { detail: "تغيّر السعر", detail_en: "The price changed" }));
    await sendSales([sale("1")], io);
    expect(queue.get("1")).toMatchObject({ status: "failed", error: "تغيّر السعر", error_en: "The price changed" });
    queue.set("1", { ...queue.get("1")!, status: "waiting" });
    io.post.mockRejectedValueOnce(new ApiError(400, "المخزون غير كافي", { detail: "المخزون غير كافي" }));
    await sendSales([queue.get("1")!], io);
    expect(queue.get("1")).toMatchObject({ status: "failed", error: "المخزون غير كافي" });
    expect(queue.get("1")!.error_en).toMatch(/^This can't be done as it is/); // nobody has translated it
  });

  it("a server error isn't a refusal: it is tried again", async () => {
    const sales = [sale("1")];
    const { io, queue } = world(sales);
    io.post.mockRejectedValueOnce(new ApiError(500, "خطأ"));
    await sendSales(sales, io);
    expect(queue.get("1")).toMatchObject({ status: "waiting", error: "خطأ" });
  });

  it("says when and in which shift it was sold, and waits when the server has no open shift for it", async () => {
    const made = "2026-12-28T08:11:00.000Z";
    const sales = [sale("1", { payload: { local_id: "lid-1", warehouse_id: "w", shift_id: "s1", items: [], created_at: made } }),
      // Kept by a till from before it said the time; and sold in a shift opened on the device.
      sale("2", { savedAt: "2026-12-28T09:00:00.000Z", payload: { local_id: "lid-2", warehouse_id: "w", shift_id: null, items: [] } })];
    const open = world(sales, "s2");
    await sendSales(sales, open.io);
    expect(open.io.post.mock.calls.map(([p]) => [p.shift_id, p.created_at])).toEqual([["s1", made], ["s2", "2026-12-28T09:00:00.000Z"]]);

    const none = world(sales, null);
    none.io.post.mockRejectedValue(new ApiError(400, "هذه الوردية مغلقة"));
    expect(await sendSales(sales, none.io)).toMatchObject({ sent: 0, failed: 0, stopped: null });
    expect(none.queue.get("1")).toMatchObject({ status: "waiting", needs_shift: true });
  });

  it("one the cashier hasn't been told of stays, with its number, until he is", async () => {
    const sales = [sale("1", { unfinished: true })];
    const { io, queue } = world(sales);
    expect(await sendSales(sales, io)).toMatchObject({ sent: 0, finished: 1 });
    expect(queue.get("1")).toMatchObject({ status: "recorded", recorded: { invoice_number: "INV-1" } });
  });

  it("leaves one the till is sending, and one it has finished with since", async () => {
    const sales = [sale("1"), sale("2")];
    const { io, queue } = world(sales);
    queue.delete("2");
    await alone("lid-1", async () => expect(await sendSales(sales, io)).toMatchObject({ sent: 0, skipped: 1 }));
    expect(io.post).not.toHaveBeenCalled();
  });

  it("leaves one that another tab is sending", async () => {
    const asked: string[] = [];
    vi.stubGlobal("navigator", { locks: { request: async (name: string, _: unknown, work: (held: null) => unknown) => { asked.push(name); return work(null); } } });
    const sales = [sale("1")];
    const { io, queue } = world(sales);
    expect(await sendSales(sales, io)).toMatchObject({ sent: 0, skipped: 1 });
    expect(asked).toEqual(["mizan-sale:lid-1"]);
    expect(io.post).not.toHaveBeenCalled();
    expect(queue.size).toBe(1);
  });

  it("tells when another tab has let go of one: answered, or closed", async () => {
    let letGo = () => {};
    const held = new Promise<void>((ok) => { letGo = ok; });
    vi.stubGlobal("navigator", { locks: { request: async (_: string, work: () => unknown) => { await held; return work(); } } });
    const then = vi.fn();
    whenReleased("lid-1", then);
    await new Promise((r) => setTimeout(r, 10));
    expect(then).not.toHaveBeenCalled();
    letGo();
    await vi.waitFor(() => expect(then).toHaveBeenCalledTimes(1), 10_000);
  });

  it("without the browser's locks, waits out the time another tab's request may take", async () => {
    vi.stubGlobal("navigator", {});
    const sales = [sale("1", { sending_since: Date.now() }), sale("2", { sending_since: Date.now() - 60_000 })];
    const { io, queue } = world(sales);
    expect(await sendSales(sales, io)).toMatchObject({ sent: 1, skipped: 1 });
    expect([...queue.keys()]).toEqual(["1"]);
  });
});

describe("a sale at the till", () => {
  const LID = "11111111-1111-4111-8111-111111111111";
  const bill = { cart: ["a"] };
  const sale: NewSale = { payload: { local_id: LID, warehouse_id: "w", shift_id: "s1", items: [] }, in_shift: true, bill };
  /** The device and the server, with what each did in order. */
  function till() {
    const did: string[] = [];
    const device = new Map<string, QueuedSale>();
    const io = {
      put: vi.fn(async (s: QueuedSale) => { device.set(s.id, s); did.push("kept"); }),
      change: vi.fn(async (id: string, next: (s: QueuedSale) => QueuedSale | undefined) => {
        const now = device.has(id) ? next(device.get(id)!) : undefined;
        if (now) device.set(id, now); else device.delete(id);
      }),
      post: vi.fn(async () => { did.push("sent"); return { id: "s", invoice_number: "INV-1" }; }),
      notKept: vi.fn(),
    } satisfies RecordIo<{ id: string; invoice_number: string }>;
    return { io, device, did };
  }

  it("is on the device before its request goes out, and leaves it only once the cashier is told", async () => {
    // The bug: it was kept only after the request had failed, so a page reloaded meanwhile lost it.
    const { io, device, did } = till();
    io.post.mockImplementation(async () => {
      expect(device.get(LID)).toMatchObject({ status: "waiting", unfinished: true, bill, payload: { local_id: LID } });
      did.push("sent");
      return { id: "s", invoice_number: "INV-1" };
    });
    expect(await recordSale(sale, true, io)).toMatchObject({ id: LID, recorded: { invoice_number: "INV-1" } });
    expect(did).toEqual(["kept", "sent"]);
    expect(device.get(LID)).toMatchObject({ status: "recorded", recorded: { invoice_number: "INV-1" }, unfinished: true });
  });

  it("doesn't send before the write has ended", async () => {
    const { io } = till();
    let written = () => {};
    io.put.mockImplementation(() => new Promise<void>((ok) => { written = ok; }));
    const going = recordSale(sale, true, io);
    await new Promise((r) => setTimeout(r, 20));
    expect(io.post).not.toHaveBeenCalled();
    written();
    await going;
    expect(io.post).toHaveBeenCalledTimes(1);
  });

  it("stays without an answer it can trust: none, a fault, an ended session, too many requests", async () => {
    for (const e of [new ApiError(0, ""), new ApiError(401, ""), new ApiError(429, ""), new ApiError(500, ""), new ApiError(503, ""), new TypeError("x")]) {
      const { io, device } = till();
      io.post.mockRejectedValue(e);
      expect(isRefusal(e)).toBe(false);
      expect(await recordSale(sale, true, io)).toMatchObject({ kept: true, why: e });
      expect(device.get(LID)).toMatchObject({ status: "waiting", unfinished: true, sending_since: undefined });
    }
  });

  it("a refusal goes back to the till with its reason, and nothing stays to be sent", async () => {
    for (const status of [400, 402, 403, 409, 422]) {
      const { io, device } = till();
      const no = new ApiError(status, "المخزون غير كافي");
      io.post.mockRejectedValue(no);
      await expect(recordSale(sale, true, io)).rejects.toBe(no);
      expect(device.size).toBe(0);
    }
  });

  it("without a connection it is kept and nothing is sent", async () => {
    const { io, device } = till();
    expect(await recordSale(sale, false, io)).toEqual({ id: LID, kept: true });
    expect(io.post).not.toHaveBeenCalled();
    expect(device.get(LID)).toMatchObject({ status: "waiting", unfinished: true });
  });

  it("a device that can't keep it says so, and never that it kept it", async () => {
    const full = () => { const x = till(); x.io.put.mockRejectedValue(new DOMException("full", "QuotaExceededError")); return x; };
    const sent = full();
    expect(await recordSale(sale, true, sent.io)).toHaveProperty("recorded");
    expect(sent.io.notKept).toHaveBeenCalled();

    const lost = full();
    lost.io.post.mockRejectedValue(new ApiError(0, ""));
    await expect(recordSale(sale, true, lost.io)).rejects.toEqual(new NotKept(true));

    const offline = full();
    await expect(recordSale(sale, false, offline.io)).rejects.toEqual(new NotKept(false));
    expect(offline.io.post).not.toHaveBeenCalled();
  });

  it("is sent once, whoever else tries meanwhile", async () => {
    const { io } = till();
    const [a, b] = await Promise.all([recordSale(sale, true, io), recordSale(sale, true, io)]);
    expect(io.post).toHaveBeenCalledTimes(1);
    expect([a, b].filter((r) => "recorded" in r)).toHaveLength(1);
  });
});
