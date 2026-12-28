import { describe, expect, it, vi } from "vitest";
import { ApiError, isUnreachable } from "@/lib/api";
import { newLocalId, type QueuedSale, type SendIo, sendSales, withLocalId } from "../offline";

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
      post: vi.fn<SendIo["post"]>(async (p) => { if (!recorded.has(p.local_id)) recorded.set(p.local_id, p.shift_id); }),
      currentShift: async () => (shift ? { id: shift } : null),
      save: async (s: QueuedSale) => void queue.set(s.id, s),
      remove: async (id: string) => void queue.delete(id),
    } satisfies SendIo;
    return { io, queue, recorded };
  }

  it("empties the queue in order", async () => {
    const sales = [sale("1"), sale("2")];
    const { io, queue, recorded } = world(sales);
    expect(await sendSales(sales, io)).toEqual({ sent: 2, failed: 0, stopped: null });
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
    expect(await sendSales(sales, io)).toEqual({ sent: 1, failed: 1, stopped: null });
    expect(queue.get("1")).toMatchObject({ status: "failed", error: "المخزون غير كافي" });
  });

  it("a server error isn't a refusal: it is tried again", async () => {
    const sales = [sale("1")];
    const { io, queue } = world(sales);
    io.post.mockRejectedValueOnce(new ApiError(500, "خطأ"));
    await sendSales(sales, io);
    expect(queue.get("1")).toMatchObject({ status: "waiting", error: "خطأ" });
  });

  it("a sale whose shift has closed goes into the open one, or waits for one", async () => {
    const sales = [sale("1")];
    const open = world(sales, "s2");
    await sendSales(sales, open.io);
    expect(open.recorded.get("lid-1")).toBe("s2");

    const none = world(sales, null);
    none.io.post.mockRejectedValue(new ApiError(400, "هذه الوردية مغلقة"));
    expect(await sendSales(sales, none.io)).toEqual({ sent: 0, failed: 0, stopped: null });
    expect(none.queue.get("1")).toMatchObject({ status: "waiting", needs_shift: true });
  });
});
