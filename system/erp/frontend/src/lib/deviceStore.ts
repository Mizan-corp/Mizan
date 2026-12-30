/**
 * What the app keeps on the device (IndexedDB "mizan"): the sales waiting to be sent (`sale_queue`)
 * and the last answers of the server a till needs to go on selling (`kv`).
 */
const DB_NAME = "mizan";
export const SALE_QUEUE = "sale_queue";
export const KV = "kv";

/** A device that doesn't answer keeps nothing: a sale doesn't wait for it for ever. */
const PATIENCE_MS = 5000;

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    setTimeout(() => reject(new Error("IndexedDB doesn't open")), PATIENCE_MS);
    const req = indexedDB.open(DB_NAME, 2);
    req.onupgradeneeded = () => {
      const has = req.result.objectStoreNames;
      if (!has.contains(SALE_QUEUE)) req.result.createObjectStore(SALE_QUEUE, { keyPath: "id" });
      if (!has.contains(KV)) req.result.createObjectStore(KV);
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

/** Work on a store in a transaction of its own; resolves once it is committed, not before. A sale is
 * flushed to the disk first ("strict"), so it outlives a power cut and not only a closed page. */
export async function idb<T>(store: string, mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest): Promise<T> {
  const db = await open();
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await new Promise<T>((resolve, reject) => {
      const sale = store === SALE_QUEUE;
      const t = db.transaction(store, mode, sale ? { durability: "strict" } : undefined);
      // Aborted, so that a sale said not to be kept isn't written after all. One already being committed
      // can't be: abort() throws, and the sale is waited for, since it may well be kept.
      if (sale) timer = setTimeout(() => { try { t.abort(); } catch { /* it completes, or aborts by itself */ } }, PATIENCE_MS);
      const req = fn(t.objectStore(store));
      t.oncomplete = () => resolve(req.result as T);
      // A request's error aborts it too, and only then does the transaction say which.
      t.onabort = () => reject(t.error ?? new Error("IndexedDB doesn't answer"));
    });
  } finally {
    clearTimeout(timer);
    db.close();
  }
}

/** Reads an entry and writes what `next` makes of it (undefined removes it) in one step, so that two
 * tabs can't both act on it. Returns what was there. */
export function change<T>(store: string, key: string, next: (value: T) => T | undefined): Promise<T | undefined> {
  return idb<T | undefined>(store, "readwrite", (s) => {
    const req = s.get(key);
    req.onsuccess = () => {
      if (req.result === undefined) return;
      const value = next(req.result as T);
      if (value === undefined) s.delete(key);
      else s.put(value);
    };
    return req;
  });
}

export const kvGet = <T>(key: string) => idb<T | undefined>(KV, "readonly", (s) => s.get(key));
export const kvSet = (key: string, value: unknown) => idb<void>(KV, "readwrite", (s) => s.put(value, key));
export const kvDelete = (key: string) => idb<void>(KV, "readwrite", (s) => s.delete(key));

/** A shift opened without a connection, still to be opened on the server: `shift|<user>|<branch>`. */
export const SHIFT_KEY = "shift|";

/** A refused sale put back in the cart, for the server to write down: `letgo|<user>|<sale>`. */
export const LET_GO_KEY = "letgo|";

/** When this device last synced as a cashier's till: `synced|<user>|<branch>`. A manager who signs in on it reads it. */
export const SYNCED_KEY = "synced|";

/** Drop the answers kept for anyone but `exceptUserId` (or for everyone): customers' names and
 * balances don't stay on a shared device. What is still to be sent is never dropped. */
export async function forgetAnswers(exceptUserId?: string): Promise<void> {
  const keys = await idb<IDBValidKey[]>(KV, "readonly", (s) => s.getAllKeys());
  for (const k of keys.map(String)) {
    if (!k.startsWith(SHIFT_KEY) && !k.startsWith(SYNCED_KEY) && !k.startsWith(LET_GO_KEY) && !(exceptUserId && k.startsWith(`${exceptUserId}|`))) await kvDelete(k);
  }
}
