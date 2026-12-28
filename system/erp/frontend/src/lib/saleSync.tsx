// The sales saved on this device and their sending (lib/offline): one store for the till, the shifts
// screen and the shell, which sends them whatever screen is open.
import { useEffect } from "react";
import { create } from "zustand";
import { useQueryClient } from "@tanstack/react-query";
import { useToast } from "@/components/ui";
import { api, ApiError, isUnreachable } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { checkConnection, isReachable, noteConnection, remembered, useConnection } from "./connection";
import { forgetAnswers, idb, KV, kvDelete, kvSet, SHIFT_KEY } from "./deviceStore";
import { useErpText } from "./erpStrings";
import { listQueue, type QueuedSale, removeSale, sendSales, updateSale } from "./offline";
import "./saleSyncStrings";

const RETRY_MS = 10_000;

interface SaleSyncState { all: QueuedSale[]; sending: boolean; last: SendResult | null }
const useStore = create<SaleSyncState>(() => ({ all: [], sending: false, last: null }));

/** What a sent sale changes: the sales, the drawer, and the stock the till keeps. */
const CHANGED = ["sales", "report", "shift", "shifts", "shift-summary", "shift-txs", "dash", "till-kept", "pos-products"];

const isMine = (s: QueuedSale, userId: string | undefined) => !s.user_id || s.user_id === userId;

export async function refreshQueue(): Promise<void> {
  useStore.setState({ all: await listQueue().catch(() => []) });
}

/** The signed-in user's saved sales, and those a colleague made on this device and has to send. */
export function useSaleQueue() {
  const { all, sending } = useStore();
  const userId = useAuth((s) => s.user?.id);
  const mine = all.filter((s) => isMine(s, userId));
  return {
    sending,
    mine,
    waiting: mine.filter((s) => s.status === "waiting"),
    failed: mine.filter((s) => s.status === "failed"),
    others: all.filter((s) => !isMine(s, userId)),
  };
}

// ── A shift opened without a connection ───────────────────────────────────────────────────────

export interface PendingShift { warehouse_id: string; initial_amount: string; at: string }
const shiftKey = (warehouseId: string) => `${SHIFT_KEY}${useAuth.getState().user?.id ?? "-"}|${warehouseId}`;
export const savePendingShift = (s: PendingShift) => kvSet(shiftKey(s.warehouse_id), s);

export async function pendingShifts(): Promise<PendingShift[]> {
  const prefix = shiftKey("");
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

const currentShift = (warehouse_id: string) =>
  api.get<{ id: string } | null>("/shifts/current", { warehouse_id }, { timeoutMs: 8000 });

/** Open on the server the shifts opened on the device, before their sales. A refusal ends it: the
 * cashier is told, and opens one again. */
async function sendShifts(): Promise<void> {
  for (const s of await pendingShifts()) {
    try {
      if (!(await currentShift(s.warehouse_id))) {
        await api.post("/shifts/open", { warehouse_id: s.warehouse_id, initial_amount: s.initial_amount }, { timeoutMs: 20_000 });
      }
    } catch (e) {
      const refused = e instanceof ApiError && !isUnreachable(e) && e.status !== 401 && e.status !== 429 && e.status < 500;
      if (refused) await kvDelete(shiftKey(s.warehouse_id));
      throw e;
    }
    await kvDelete(shiftKey(s.warehouse_id));
  }
}

// ── Sending ───────────────────────────────────────────────────────────────────────────────────

/** One sender at a time, across this device's tabs. */
async function alone<T>(work: () => Promise<T>): Promise<T | null> {
  if (useStore.getState().sending) return null;
  const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
  if (!locks) return work();
  return locks.request("mizan-sale-sync", { ifAvailable: true }, (lock) => (lock ? work() : null));
}

export interface SendResult { sent: number; failed: number; shiftError: string | null }

export function sendWaiting(): Promise<SendResult | null> {
  return alone(async () => {
    const userId = useAuth.getState().user?.id;
    if (!userId || !useAuth.getState().token) return null;
    const result: SendResult = { sent: 0, failed: 0, shiftError: null };
    useStore.setState({ sending: true });
    try {
      try {
        await sendShifts();
      } catch (e) {
        if (isUnreachable(e)) { noteConnection(false); return result; }
        if (e instanceof ApiError && e.status === 401) return result;
        result.shiftError = (e as Error).message;
      }
      const waiting = (await listQueue()).filter((s) => isMine(s, userId) && s.status === "waiting");
      const done = await sendSales(waiting, {
        post: (payload) => {
          // Someone else may have signed in on the way: a sale is never sent as another cashier's.
          if (useAuth.getState().user?.id !== userId) throw new ApiError(401, "");
          return api.post("/sales", payload, { timeoutMs: 20_000 });
        },
        currentShift, save: updateSale, remove: removeSale,
      });
      if (done.stopped && isUnreachable(done.stopped)) noteConnection(false);
      Object.assign(result, { sent: done.sent, failed: done.failed });
      return result;
    } finally {
      const news = result.sent || result.failed || result.shiftError;
      useStore.setState({ sending: false, ...(news ? { last: result } : {}) });
      await refreshQueue();
    }
  });
}

export async function retrySale(sale: QueuedSale): Promise<void> {
  await updateSale({ ...sale, status: "waiting", error: undefined, needs_shift: false });
  await refreshQueue();
}

export async function discardSale(id: string): Promise<void> {
  await removeSale(id);
  await refreshQueue();
}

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
    window.addEventListener("offline", lost);
    window.addEventListener("online", back);
    return () => { window.removeEventListener("offline", lost); window.removeEventListener("online", back); };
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
    if (last.sent) {
      toast("success", tf("أُرسلت الفواتير المحفوظة على هذا الجهاز ({n})", { n: last.sent }));
      for (const key of CHANGED) void qc.invalidateQueries({ queryKey: [key] });
    }
    if (last.failed) toast("error", t("لم يقبل الخادم بعض الفواتير المحفوظة. افتح نقطة البيع لتعرف السبب."));
    if (last.shiftError) toast("error", tf("لم تُفتح الوردية التي بدأتها دون اتصال: {why}", { why: last.shiftError }));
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
