// The sales saved on this device and their sending (lib/offline): one store for the till, the shifts
// screen and the shell, which sends them whatever screen is open.
import { useEffect } from "react";
import { create } from "zustand";
import { useQueryClient } from "@tanstack/react-query";
import { useToast } from "@/components/ui";
import { api, ApiError, isUnreachable } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { readAccess } from "./access";
import type { SaleResult } from "./alreadyRecorded";
import { checkConnection, isReachable, noteConnection, remembered, useConnection } from "./connection";
import { forgetAnswers, idb, KV, kvDelete, kvGet, kvSet, LET_GO_KEY, SHIFT_KEY } from "./deviceStore";
import { useErpText } from "./erpStrings";
import {
  beingSent, changeSale, getSale, listQueue, newLocalId, type NewSale, putSale, type QueuedSale, type RecordedSale, recordSale, removeSale, seenSale, sendSales, whenReleased,
} from "./offline";
import "./saleSyncStrings";

const RETRY_MS = 10_000;

interface SaleSyncState { all: QueuedSale[]; out: Set<string>; sending: boolean; last: SendResult | null; keeps: boolean; read: boolean }
const useStore = create<SaleSyncState>(() => ({ all: [], out: new Set(), sending: false, last: null, keeps: true, read: false }));

/** Whether this device keeps sales: not with its storage full, or in some private windows. */
export const useDeviceKeeps = () => useStore((s) => s.keeps);
export async function checkDeviceKeeps(): Promise<void> {
  useStore.setState({ keeps: await kvSet("probe", Date.now()).then(() => true, () => false) });
}

/** What a sent sale changes: the sales, the drawer, and the stock the till keeps. */
const CHANGED = ["sales", "report", "shift", "shifts", "shift-summary", "shift-txs", "dash", "till-kept", "pos-products"];

const isMine = (s: QueuedSale, userId: string | undefined) => !s.user_id || s.user_id === userId;

const awaited = new Set<string>();
export async function refreshQueue(): Promise<void> {
  const [all, out] = await Promise.all([listQueue().catch(() => []), beingSent()]);
  useStore.setState({ all, out, read: true });
  // Being sent by a page that may close: what became of it then shows at once, not at the next round.
  for (const { payload: { local_id }, unfinished } of all) {
    if (!unfinished || !out.has(local_id) || awaited.has(local_id)) continue;
    awaited.add(local_id);
    whenReleased(local_id, () => { awaited.delete(local_id); void refreshQueue(); });
  }
}

/** The signed-in user's saved sales, and those a colleague made on this device and has to send. */
export function useSaleQueue() {
  const { all, out, sending } = useStore();
  const userId = useAuth((s) => s.user?.id);
  // One the server has recorded is no longer kept for it: only to be told of.
  const mine = all.filter((s) => isMine(s, userId) && s.status !== "recorded");
  return {
    sending,
    mine,
    waiting: mine.filter((s) => s.status === "waiting"),
    failed: mine.filter((s) => s.status === "failed"),
    others: all.filter((s) => !isMine(s, userId) && s.status !== "recorded"),
    /** Anyone's that the server had already, recorded another way than they were kept: they stay until somebody has seen that. */
    otherwise: all.filter((s) => s.status === "recorded" && !s.unfinished),
    /** The cashier hasn't seen what became of them, and no page is there to tell: it was closed. */
    unfinished: all.filter((s) => isMine(s, userId) && s.unfinished && !out.has(s.payload.local_id)),
  };
}

/** The signed-in user's saved sales, read from the device when nothing has read them yet: a till just opened may ask before. */
export async function savedHere(): Promise<QueuedSale[]> {
  if (!useStore.getState().read) await refreshQueue();
  const userId = useAuth.getState().user?.id;
  return useStore.getState().all.filter((s) => isMine(s, userId) && s.status !== "recorded");
}

/** Records a sale at the till: see `recordSale`. */
export async function checkout<R extends RecordedSale>(sale: NewSale, online: boolean, post: () => Promise<R>) {
  return recordSale<R>(sale, online, {
    put: async (s) => { await putSale(s); useStore.setState({ keeps: true }); },
    notKept: () => useStore.setState({ keeps: false }),
    change: changeSale, post,
  }).finally(refreshQueue);
}

/** The cashier has been told what became of a sale. */
export async function told(id: string): Promise<void> {
  await seenSale(id).catch(() => undefined);
  await refreshQueue();
}

// ── A shift opened without a connection ───────────────────────────────────────────────────────

/** `local_id`: the device's own id for it, so that sent twice it is opened once. `for_them`: a manager opens it in a stopped cashier's name; otherwise its cashier opened it, on this device. */
export interface PendingShift { local_id?: string; warehouse_id: string; initial_amount: string; at: string; for_them?: boolean }
const shiftKey = (warehouseId: string, userId = useAuth.getState().user?.id) => `${SHIFT_KEY}${userId ?? "-"}|${warehouseId}`;
export const savePendingShift = (s: PendingShift) => kvSet(shiftKey(s.warehouse_id), s);

export async function pendingShifts(userId?: string): Promise<PendingShift[]> {
  const prefix = shiftKey("", userId);
  const keys = (await idb<IDBValidKey[]>(KV, "readonly", (s) => s.getAllKeys())).map(String).filter((k) => k.startsWith(prefix));
  return Promise.all(keys.map((k) => idb<PendingShift>(KV, "readonly", (s) => s.get(k))));
}

/** The id of a shift opened without a connection: the server gives it its own when it is sent. */
export const LOCAL_SHIFT = "local";

/** The user's open shift in a branch: the server's (its last answer, with no connection), or the one
 * opened on this device. */
export async function shiftHere(warehouse_id: string): Promise<{ id: string; started_at: string } | null> {
  const open = await remembered<{ id: string; started_at: string } | null>("/shifts/current", { warehouse_id });
  if (open) return open;
  const local = (await pendingShifts().catch(() => [])).find((s) => s.warehouse_id === warehouse_id);
  return local ? { id: LOCAL_SHIFT, started_at: local.at } : null;
}

const currentShift = (warehouse_id: string, soldBy?: string) => soldBy
  ? api.get<{ id: string }[]>("/shifts", { warehouse_id, cashier_id: soldBy, open_only: "true" }, { timeoutMs: 8000 }).then((s) => s[0] ?? null)
  : api.get<{ id: string } | null>("/shifts/current", { warehouse_id }, { timeoutMs: 8000 });

/** The waiting sales made in a shift opened on this device say which it is: closed since, it still takes them. */
async function nameShift(warehouse_id: string, seller: string | undefined, shift_id: string): Promise<void> {
  for (const s of await listQueue()) {
    if (s.user_id !== seller || s.payload.warehouse_id !== warehouse_id || !s.in_shift || s.payload.shift_id) continue;
    await changeSale(s.id, (x) => ({ ...x, payload: { ...x.payload, shift_id } }));
  }
}

/** Open on the server the shifts opened on the device, before their sales. A refusal ends it: the
 * cashier is told, and opens one again. */
async function sendShifts(soldBy?: string): Promise<void> {
  for (const s of await pendingShifts(soldBy)) {
    try {
      if (!(await currentShift(s.warehouse_id, soldBy))) {
        const opened = await api.post<{ id: string }>("/shifts/open", { local_id: s.local_id, warehouse_id: s.warehouse_id, initial_amount: s.initial_amount, opened_at: s.at, ...(soldBy && { cashier_id: soldBy, cashier_opened: !s.for_them }) }, { timeoutMs: 20_000 });
        await nameShift(s.warehouse_id, soldBy ?? useAuth.getState().user?.id, opened.id);
      }
    } catch (e) {
      const refused = e instanceof ApiError && !isUnreachable(e) && e.status !== 401 && e.status !== 429 && e.status < 500;
      if (refused) await kvDelete(shiftKey(s.warehouse_id, soldBy));
      throw e;
    }
    await kvDelete(shiftKey(s.warehouse_id, soldBy));
  }
}

// ── Sending ───────────────────────────────────────────────────────────────────────────────────

/** One sender of the queue at a time, across this device's tabs. */
async function oneSender<T>(work: () => Promise<T>): Promise<T | null> {
  if (useStore.getState().sending) return null;
  const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
  if (!locks) return work();
  return locks.request("mizan-sale-sync", { ifAvailable: true }, (lock) => (lock ? work() : null));
}

export interface SendResult { sent: number; failed: number; finished: number; skipped: number; shiftError: string | null; theirs?: boolean }

/** The signed-in user's waiting sales, or those of `soldBy`: a colleague whose access is stopped, who can't
 * sign in to send them. The server checks both, and records them as sold by the one and sent by the other. */
export function sendWaiting(soldBy?: string): Promise<SendResult | null> {
  return oneSender(async () => {
    const userId = useAuth.getState().user?.id;
    if (!userId || !useAuth.getState().token) return null;
    const result: SendResult = { sent: 0, failed: 0, finished: 0, skipped: 0, shiftError: null, theirs: !!soldBy };
    useStore.setState({ sending: true });
    try {
      try {
        await sendShifts(soldBy);
      } catch (e) {
        if (isUnreachable(e)) { noteConnection(false); return result; }
        if (e instanceof ApiError && e.status === 401) return result;
        result.shiftError = (e as Error).message;
      }
      const waiting = (await listQueue()).filter((s) => (soldBy ? s.user_id === soldBy : isMine(s, userId)) && s.status === "waiting");
      // A stopped cashier won't be back to see what became of a sale: it leaves the device once recorded.
      const seen = (s: QueuedSale): QueuedSale => (soldBy ? { ...s, unfinished: undefined } : s);
      const done = await sendSales(waiting, {
        post: (payload) => {
          // Someone else may have signed in on the way: a sale is never sent as another cashier's.
          if (useAuth.getState().user?.id !== userId) throw new ApiError(401, "");
          return api.post<SaleResult>("/sales", soldBy ? { ...payload, sold_by: soldBy } : payload, { timeoutMs: 20_000 });
        },
        currentShift: (warehouseId) => currentShift(warehouseId, soldBy),
        get: (id) => getSale(id).then((s) => s && seen(s)),
        change: (id, next) => changeSale(id, (s) => next(seen(s))),
        planEnded: () => readAccess().then((a) => !!a.ended, () => false),
      });
      const { stopped, ...counts } = done;
      if (stopped && isUnreachable(stopped)) noteConnection(false);
      else if (!soldBy) await sendLetGo().catch(() => undefined);
      return Object.assign(result, counts);
    } finally {
      const news = result.sent || result.failed || result.finished || result.shiftError;
      useStore.setState({ sending: false, ...(news ? { last: result } : {}) });
      await refreshQueue();
    }
  });
}

/** A stopped cashier's sales made after their shift was closed from another device have none to go into: one more
 * shift of theirs takes them, from the first of these sales, and a manager counts and closes it. */
export async function sendInNewShift(soldBy: string): Promise<SendResult | null> {
  const left = (await listQueue()).filter((s) => s.user_id === soldBy && s.status === "waiting" && s.needs_shift);
  for (const warehouse_id of new Set(left.map((s) => s.payload.warehouse_id))) {
    const at = left.filter((s) => s.payload.warehouse_id === warehouse_id).map((s) => s.savedAt).sort()[0];
    await kvSet(shiftKey(warehouse_id, soldBy), { local_id: newLocalId(), warehouse_id, initial_amount: "0", at, for_them: true } satisfies PendingShift);
  }
  return sendWaiting(soldBy);
}

export async function retrySale(sale: QueuedSale): Promise<void> {
  await changeSale(sale.id, (s) => ({ ...s, status: "waiting", error: undefined, error_en: undefined, needs_shift: false, needs_renewal: false }));
  await refreshQueue();
}

// ── A refused sale that leaves the device (server: pos/let_go.py) ─────────────────────────

/** What the server is told of it: it never had it, so this is all there is to write down. */
const letGo = (s: QueuedSale) => {
  const { warehouse_id, shift_id } = s.payload;
  return {
    local_id: s.payload.local_id, warehouse_id, cashier_id: s.user_id, shift_id: shift_id === LOCAL_SHIFT ? null : shift_id, sold_at: s.savedAt, refused: s.error?.slice(0, 1000),
    total: s.summary?.total, cash: s.summary?.cash, lines: (s.summary?.lines ?? []).map(({ name, qty }) => ({ name, qty })),
  };
};
const LET_GO = "/pos/offline/let-go", WAIT = { timeoutMs: 8000 };

/** Deletes it once the server has written that and why, so not without a connection. Its number, when it had been recorded after all. */
export async function discardSale(sale: QueuedSale, reason: string): Promise<string | null> {
  const { recorded } = await api.post<{ recorded: string | null }>(LET_GO, { ...letGo(sale), reason }, WAIT);
  await removeSale(sale.id);
  await refreshQueue();
  return recorded;
}

/** One put back in the cart is written down too. The cart doesn't wait for it: with no connection it is told later. */
export async function tellBackInCart(sale: QueuedSale): Promise<void> {
  await kvSet(`${LET_GO_KEY}${sale.user_id}|${sale.id}`, { ...letGo(sale), to_cart: true });
  await sendLetGo();
}
async function sendLetGo(): Promise<void> {
  const prefix = `${LET_GO_KEY}${useAuth.getState().user?.id}|`;
  const keys = (await idb<IDBValidKey[]>(KV, "readonly", (s) => s.getAllKeys())).map(String).filter((k) => k.startsWith(prefix));
  for (const k of keys) {
    try {
      await api.post(LET_GO, await kvGet(k), WAIT);
    } catch (e) {
      if (isUnreachable(e)) noteConnection(false); // so that it is told of when the connection is back
      if (!(e instanceof ApiError) || isUnreachable(e) || e.status === 401 || e.status === 429 || e.status >= 500) return; // next time
    }
    await kvDelete(k);
  }
}

/** What to do about sales the server refused: the till has the button that says why, and other pages say where the till is. */
export const notRecorded = (path: string) => (/^\/pos(\/new)?\/?$/.test(path.replace(/^\/c\/[^/]+/, ""))
  ? "فيه فواتير محفوظة ما اتسجّلتش. دوس على «ما اتسجّلتش، شوف السبب»."
  : "فيه فواتير محفوظة ما اتسجّلتش. افتح نقطة البيع تشوف السبب وتعمل إيه.");

/** Mounted once in the shell: watches the connection, and sends what is waiting when it is back, when
 * the app opens and after signing in again. */
export function SaleSync() {
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t, tf } = useErpText();
  const reachable = useConnection((s) => s.reachable);
  const userId = useAuth((s) => s.user?.id);
  const waiting = useSaleQueue().waiting.length;
  const last = useStore((s) => s.last);

  useEffect(() => {
    const lost = () => noteConnection(false);
    const back = () => void checkConnection();
    const look = () => void refreshQueue(); // another tab may have changed it
    window.addEventListener("offline", lost);
    window.addEventListener("online", back);
    window.addEventListener("focus", look);
    return () => {
      window.removeEventListener("offline", lost);
      window.removeEventListener("online", back);
      window.removeEventListener("focus", look);
    };
  }, []);

  useEffect(() => {
    if (reachable) return;
    const timer = setInterval(() => void checkConnection(), RETRY_MS);
    // What was read while the connection was gone came from the device: read it again.
    return () => { clearInterval(timer); if (isReachable()) void qc.invalidateQueries(); };
  }, [reachable, qc]);

  // Told here whoever asked for the sending: the shell, or a button in the till or the shift dialogs.
  useEffect(() => {
    if (!last) return;
    useStore.setState({ last: null });
    if (last.sent) toast("success", tf("أُرسلت الفواتير المحفوظة على هذا الجهاز ({n})", { n: last.sent }));
    if (last.sent || last.finished) for (const key of CHANGED) void qc.invalidateQueries({ queryKey: [key] });
    if (last.failed) toast("error", t(notRecorded(window.location.pathname)));
    if (last.shiftError) {
      toast("error", tf(last.theirs ? "لم تُفتح الوردية التي بدأها زميلك دون اتصال: {why}" : "لم تُفتح الوردية التي بدأتها دون اتصال: {why}", { why: last.shiftError }));
    }
  }, [last]);

  useEffect(() => {
    if (!userId) return;
    void forgetAnswers(userId).catch(() => undefined);
    void refreshQueue();
  }, [userId]);

  useEffect(() => {
    if (!userId || !reachable) return;
    void sendWaiting();
    if (!waiting) return;
    const timer = setInterval(() => void sendWaiting(), 3 * RETRY_MS); // a server error, or a sale waiting for a shift
    return () => clearInterval(timer);
  }, [userId, reachable, waiting]);

  return null;
}
