// What this device counted and the server doesn't have yet. Each entry is written to the device before
// anything else, and leaves only when the server names it, so a dead battery, a closed page or a lost
// answer loses nothing; one sent twice counts once.
import { create } from "zustand";
import { ApiError, isUnreachable } from "@/lib/api";
import { noteConnection } from "@app/lib/connection";
import { newLocalId } from "@app/lib/offline";
import { type Entry, type NewProduct, send, type Sent } from "./api";

export interface Pending extends Entry {
  stocktake_id: string;
  user_id: string;
  /** Theirs, for whoever signs in on this device after them. */
  user_name?: string;
  /** The product this entry's `product_id` stands for, when it was named on this device. */
  product?: NewProduct;
  /** Why the server will never take it: shown until it is read. */
  refused?: string;
}

const STORE = "entries";
const BATCH = 400;

function database(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open("mizan-stocktake", 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "id" });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function work<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest | void): Promise<T> {
  const db = await database();
  try {
    return await new Promise<T>((resolve, reject) => {
      const t = db.transaction(STORE, mode);
      const req = fn(t.objectStore(STORE));
      t.oncomplete = () => resolve((req ? req.result : undefined) as T);
      t.onerror = t.onabort = () => reject(t.error);
    });
  } finally {
    db.close();
  }
}

interface State {
  entries: Pending[];
  loaded: boolean;
  /** The browser keeps nothing (a private window): what isn't sent yet is lost with the page. */
  unsafe: boolean;
  /** What this device sent after its count was closed: kept there, not in the stock. */
  late: Pending[];
  /** What the server said when it turned a request away. */
  error: string | null;
}
export const useQueue = create<State>(() => ({ entries: [], loaded: false, unsafe: false, late: [], error: null }));
const set = useQueue.setState;
const inOrder = (a: Pending, b: Pending) => a.counted_at.localeCompare(b.counted_at);

/** What is on this device of other people, per person: only they can send it. */
export function heldOfOthers(entries: Pending[], me: string, stocktake?: string): { user_id: string; name?: string; waiting: number }[] {
  const out = new Map<string, { user_id: string; name?: string; waiting: number }>();
  for (const e of entries) {
    if (e.user_id === me || e.refused || (stocktake && e.stocktake_id !== stocktake)) continue;
    const had = out.get(e.user_id);
    out.set(e.user_id, { user_id: e.user_id, name: e.user_name ?? had?.name, waiting: (had?.waiting ?? 0) + 1 });
  }
  return [...out.values()];
}

export async function loadQueue(): Promise<void> {
  if (useQueue.getState().loaded) return;
  try {
    const found = await work<Pending[]>("readonly", (s) => s.getAll());
    // Something may have been counted while the device was still reading.
    set((q) => ({ loaded: true, entries: [...found.filter((f) => !q.entries.some((e) => e.id === f.id)), ...q.entries].sort(inOrder) }));
  } catch {
    set({ loaded: true, unsafe: true });
  }
}

let last = 0;
/** Times that only go up, on this device: the server puts entries in the same order. */
function now(): string {
  last = Math.max(Date.now(), last + 1);
  return new Date(last).toISOString();
}

export function keep(entry: Omit<Pending, "id" | "counted_at">): void {
  const e: Pending = { ...entry, id: newLocalId(), counted_at: now() };
  set((q) => ({ entries: [...q.entries, e] }));
  void work("readwrite", (s) => s.put(e)).catch(() => set({ unsafe: true }));
}

function drop(ids: Set<string>): void {
  set((q) => ({ entries: q.entries.filter((e) => !ids.has(e.id)) }));
  void work("readwrite", (s) => ids.forEach((id) => s.delete(id))).catch(() => undefined);
}

export const forgetRefused = (stocktake: string) =>
  drop(new Set(useQueue.getState().entries.filter((e) => e.refused && e.stocktake_id === stocktake).map((e) => e.id)));

let sending = false;
/** Sends what this person counted, also for a stocktake that was closed since (kept there as late).
 * `took` hears of each answer before its entries leave the device, so no number flickers. */
export async function sendQueue(user: string, took: (stocktake: string, sent: Pending[], answer: Sent) => void): Promise<void> {
  if (sending) return;
  sending = true;
  try {
    for (;;) {
      const mine = useQueue.getState().entries.filter((e) => e.user_id === user && !e.refused);
      if (!mine.length) break;
      const stocktake = mine[0].stocktake_id;
      const here = mine.filter((e) => e.stocktake_id === stocktake), batch = here.slice(0, BATCH);
      const named = new Map(batch.flatMap((e) => (e.product ? [[e.product.id, e.product] as const] : [])));
      const answer = await send(stocktake, batch.map(({ id, product_id, op, qty, round, counted_at, elsewhere }) => ({ id, product_id, op, qty, round, counted_at, elsewhere })), [...named.values()], here.length - batch.length);
      noteConnection(true);
      const why = new Map(answer.refused.map((r) => [r.id, r.reason]));
      const done = new Set([...answer.saved, ...why.keys()]);
      if (!batch.some((e) => done.has(e.id))) break; // an answer about nothing we sent: try again later
      took(stocktake, batch.filter((e) => answer.saved.includes(e.id)), answer);
      if (answer.late) set((q) => ({ late: [...q.late, ...batch.filter((e) => answer.saved.includes(e.id))] }));
      drop(new Set(answer.saved));
      if (why.size) {
        const refused = batch.filter((e) => why.has(e.id)).map((e) => ({ ...e, refused: why.get(e.id) }));
        set((q) => ({ entries: q.entries.map((e) => refused.find((r) => r.id === e.id) ?? e) }));
        void work("readwrite", (s) => refused.forEach((r) => s.put(r))).catch(() => undefined);
      }
    }
    set({ error: null });
  } catch (e) {
    if (isUnreachable(e)) noteConnection(false);
    else set({ error: e instanceof ApiError ? e.message : String(e) });
  } finally {
    sending = false;
  }
}
