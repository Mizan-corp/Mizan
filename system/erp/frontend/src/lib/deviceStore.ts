/**
 * What the app keeps on the device (IndexedDB "mizan"): the sales waiting to be sent (`sale_queue`)
 * and the last answers of the server a till needs to go on selling (`kv`).
 */
const DB_NAME = "mizan";
export const SALE_QUEUE = "sale_queue";
export const KV = "kv";

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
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

/** One request in a transaction of its own; resolves once it is written to disk, not before. */
export async function idb<T>(store: string, mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest): Promise<T> {
  const db = await open();
  try {
    return await new Promise<T>((resolve, reject) => {
      const t = db.transaction(store, mode);
      const req = fn(t.objectStore(store));
      t.oncomplete = () => resolve(req.result as T);
      t.onerror = () => reject(t.error);
      t.onabort = () => reject(t.error);
    });
  } finally {
    db.close();
  }
}

export const kvGet = <T>(key: string) => idb<T | undefined>(KV, "readonly", (s) => s.get(key));
export const kvSet = (key: string, value: unknown) => idb<void>(KV, "readwrite", (s) => s.put(value, key));
export const kvDelete = (key: string) => idb<void>(KV, "readwrite", (s) => s.delete(key));

/** A shift opened without a connection, still to be opened on the server: `shift|<user>|<branch>`. */
export const SHIFT_KEY = "shift|";

/** Drop the answers kept for anyone but `exceptUserId` (or for everyone): customers' names and
 * balances don't stay on a shared device. What is still to be sent is never dropped. */
export async function forgetAnswers(exceptUserId?: string): Promise<void> {
  const keys = await idb<IDBValidKey[]>(KV, "readonly", (s) => s.getAllKeys());
  for (const k of keys.map(String)) {
    if (!k.startsWith(SHIFT_KEY) && !(exceptUserId && k.startsWith(`${exceptUserId}|`))) await kvDelete(k);
  }
}
