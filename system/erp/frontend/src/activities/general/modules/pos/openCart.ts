// The cart being rung up, kept on the device: a reload or a closed browser doesn't lose it.
import { useEffect, useRef, useState } from "react";
import { getSale } from "@app/lib/offline";

const KEY = "mizan.open_cart|";

/** `localId`: the sale it was being paid as. Once that sale is on the device, the cart is its own; until
 * then the cart comes back with it, and keeps it when it is changed, so that paying again can't make a second sale. */
export interface OpenCart<B> { bill: B; localId?: string }

// One tab keeps the cart, and holds a lock while it is open: another tab on the same till never shows
// a copy that could be sold twice. Without locks (plain HTTP) it is the tab's own.
const locks = () => navigator.locks as LockManager | undefined;
const store = () => (locks() ? localStorage : sessionStorage);

export function readCart<B>(userId: string): OpenCart<B> | null {
  try { return JSON.parse(store().getItem(KEY + userId) ?? "null") as OpenCart<B> | null; } catch { return null; }
}
function writeCart<B>(userId: string, open: OpenCart<B> | null): void {
  try {
    if (open) store().setItem(KEY + userId, JSON.stringify(open));
    else store().removeItem(KEY + userId);
  } catch { /* the device can't keep it: the till says so when it can't keep a sale */ }
}

/** The sale was recorded, refused or put back: a cart left from paying it isn't open any more. */
export function forgetCart(userId: string, localId: string): void {
  if (readCart(userId)?.localId === localId) writeCart(userId, null);
}

/** What to bring back: not a cart whose sale got as far as the device, which tells of it itself. */
export async function openCart<B>(userId: string): Promise<OpenCart<B> | null> {
  const open = readCart<B>(userId);
  if (!open?.localId) return open;
  return (await getSale(open.localId).catch(() => undefined)) ? null : open;
}

/** Keeps `bill` while `filled`, and gives back what was open. `sentAs`: the sale it went out as, with no answer yet.
 * Returns what marks it as being paid. */
export function useOpenCart<B>(userId: string | undefined, bill: B, filled: boolean, restore: (open: OpenCart<B>) => void, sentAs: () => string | null = () => null): (localId: string) => void {
  const [mine, setMine] = useState(false);
  const giveBack = useRef(restore);
  giveBack.current = restore;

  useEffect(() => {
    if (!userId) return;
    const gone = new AbortController();
    const hold = async () => {
      const open = await openCart<B>(userId);
      if (gone.signal.aborted) return;
      if (open) giveBack.current(open);
      setMine(true);
      await new Promise<void>((done) => gone.signal.addEventListener("abort", () => done()));
    };
    const l = locks();
    void (l ? l.request(KEY + userId, { signal: gone.signal }, hold).catch(() => undefined) : hold());
    return () => { gone.abort(); setMine(false); };
  }, [userId]);

  const kept = JSON.stringify(bill);
  useEffect(() => {
    if (!mine || !userId) return;
    if (!filled) writeCart(userId, null);
    else if (JSON.stringify(readCart(userId)?.bill) !== kept) writeCart(userId, { bill: JSON.parse(kept) as B, localId: sentAs() ?? undefined });
  }, [mine, userId, filled, kept]);

  return (localId) => { if (mine && userId) writeCart(userId, { bill, localId }); };
}
