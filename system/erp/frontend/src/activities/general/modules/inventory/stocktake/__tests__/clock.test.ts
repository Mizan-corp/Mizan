// @vitest-environment jsdom
// What a phone says of each count so the server can place it, whatever its clock does (#798).
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const net = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: net }));

const HOUR = 3_600_000, NOON = Date.parse("2026-12-30T12:00:00Z"), iso = (t: number) => new Date(t).toISOString();
const kept = new Map<string, unknown>(); // the device's own storage
let clock = 0, timer = 0;
const later = (seconds: number) => { clock += seconds * 1000; timer += seconds * 1000; };

/** The page as it opens: its modules fresh, its timer from nothing, and what the device kept. */
async function open() {
  timer = 0;
  vi.resetModules();
  const q = await import("../queue"), c = await import("../clock");
  await q.loadQueue();
  return { ...q, ...c, count: (qty: string) => q.keep({ stocktake_id: "s1", user_id: "me", product_id: "p1", op: "set", qty, round: 0 }) };
}
const request = <T,>(result: T) => {
  const r = { result, onsuccess: null as (() => void) | null, onerror: null, onupgradeneeded: null };
  queueMicrotask(() => r.onsuccess?.());
  return r;
};
const store = {
  getAll: () => ({ result: [...kept.values()] }), put: (e: { id: string }) => void kept.set(e.id, structuredClone(e)), delete: (id: string) => void kept.delete(id),
};
const db = { close: () => undefined, transaction: () => {
  const t = { objectStore: () => store, oncomplete: null as (() => void) | null };
  queueMicrotask(() => t.oncomplete?.());
  return t;
} };
const sent = () => (net.post.mock.calls.at(-1)![1] as { sent_at: string; entries: Record<string, unknown>[] });

beforeEach(() => {
  kept.clear();
  localStorage.clear();
  clock = NOON;
  vi.stubGlobal("indexedDB", { open: () => request(db) });
  vi.useFakeTimers({ toFake: ["Date"], now: NOON });
  vi.spyOn(performance, "now").mockImplementation(() => timer);
  net.post.mockReset().mockImplementation(async (_: string, body: { entries: { id: string }[] }) => ({ saved: body.entries.map((e) => e.id), refused: [], products: [], late: false, now: iso(NOON) }));
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
const setClock = () => vi.setSystemTime(clock);

it("says how long ago it was by the page's timer, and what the server's clock and its own said before it", async () => {
  const page = await open();
  clock = NOON + 2 * HOUR; setClock(); // two hours ahead
  page.heard(iso(NOON));
  later(10); setClock();
  page.count("20");
  later(30);
  clock -= 2 * HOUR; setClock(); // put right
  await page.sendQueue("me", () => undefined);
  expect(sent().sent_at).toBe(iso(NOON + 40_000));
  expect(sent().entries).toMatchObject([{ counted_at: iso(NOON + 2 * HOUR + 10_000), age: 30, heard_at: iso(NOON), heard_by: iso(NOON + 2 * HOUR) }]);
});

it("after a reload it no longer says how long ago, and still what it heard before the count", async () => {
  let page = await open();
  page.heard(iso(NOON - HOUR));
  later(10); setClock();
  page.count("20");
  page = await open();
  await page.sendQueue("me", () => undefined);
  expect(sent().entries).toMatchObject([{ heard_at: iso(NOON - HOUR), heard_by: iso(NOON) }]);
  expect(sent().entries[0].age).toBeUndefined();
  later(60); setClock();
  page = await open(); // and with no connection since, a new count knows what the last answer said
  page.count("3");
  expect(page.useQueue.getState().entries[0]).toMatchObject({ heard_at: iso(NOON) });
});

it("sends counts in the order they were made, also when the clock went back between them", async () => {
  let page = await open();
  clock = NOON + 2 * HOUR; setClock();
  page.count("7");
  later(5);
  clock -= 2 * HOUR; setClock();
  page.count("20");
  page = await open();
  await page.sendQueue("me", () => undefined);
  expect(sent().entries.map((e) => e.qty)).toEqual(["7", "20"]);
  expect(sent().entries[1].counted_at).toBe(iso(NOON + 5000));
});
