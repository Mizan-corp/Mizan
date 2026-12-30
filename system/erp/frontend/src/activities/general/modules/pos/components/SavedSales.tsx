// Sales saved on this device: the notice that there is no connection, the counts in the till's
// ribbon, and the list with what each one waits for or why it was refused.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CloudOff, CloudUpload, Printer, TriangleAlert } from "lucide-react";
import { Money } from "@/components/app/shared";
import { Button, ConfirmDialog, Modal, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { D, dateTime, formatTime, moneyEGP, qty } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useConnection } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import type { QueuedSale } from "@app/lib/offline";
import { discardSale, retrySale, sendInNewShift, sendWaiting, useDeviceKeeps, useSaleQueue } from "@app/lib/saleSync";
import { useTemporaryReceipt } from "../hooks/useTemporaryReceipt";
import { type Sold, temporaryNumber } from "../temporaryReceipt";
import "../posStrings";

export function ConnectionNotice({ syncedAt }: { syncedAt?: string }) {
  const { t, tf } = useErpText();
  const reachable = useConnection((s) => s.reachable);
  const keeps = useDeviceKeeps();
  if (!keeps) {
    return (
      <div role="alert" className="flex items-start gap-2 rounded-xl border border-destructive/40 bg-destructive/10 px-3 py-2.5 text-xs text-destructive-ink">
        <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
        <p className="leading-5">
          <strong>{t("الجهاز ده مش بيحفظ الفواتير (المساحة مليانة، أو نافذة خاصة).")}</strong>{" "}
          {reachable ? t("ماتقفلش الصفحة قبل ما رقم الفاتورة يظهر، ولو النت قطع البيع هيقف.") : t("والنت كمان قاطع، فالبيع واقف لحد ما يرجع.")}
        </p>
      </div>
    );
  }
  if (reachable) return null;
  return (
    <div role="status" className="flex items-start gap-2 rounded-xl border border-warning/40 bg-warning/10 px-3 py-2.5 text-xs text-warning-ink">
      <CloudOff className="mt-0.5 size-4 shrink-0" aria-hidden />
      <p className="leading-5">
        <strong>{t("مفيش نت، وكمّل بيع عادي.")}</strong>{" "}
        {t("الفواتير بتتحفظ على الجهاز ده، وهتتبعت لوحدها لما النت يرجع.")}
        {syncedAt && <> {tf("الأسعار والمخزون زي ما كانوا الساعة {time}.", { time: formatTime(syncedAt) })}</>}
      </p>
    </div>
  );
}

export function SavedSalesChips({ onOpen }: { onOpen: () => void }) {
  const { tf } = useErpText();
  const { waiting, failed, others } = useSaleQueue();
  const stopped = useStoppedSellers();
  const toSend = others.filter((s) => stopped.some((u) => u.id === s.user_id)).length; // by the reader, not by themselves
  const later = waiting.length + others.length - toSend;
  const chip = "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 pointer-coarse:min-h-11 pointer-coarse:px-4 text-[11px] font-bold transition";
  const open = () => { sound.click(); onOpen(); };
  return (
    <>
      {later > 0 && (
        <button type="button" onClick={open} className={`${chip} bg-primary/10 text-primary hover:bg-primary/20`}>
          <CloudUpload size={12} aria-hidden /> {tf("محفوظة على الجهاز، هتتبعت لوحدها: {n}", { n: later })}
        </button>
      )}
      {toSend > 0 && (
        <button type="button" onClick={open} className={`${chip} bg-warning/10 text-warning-ink hover:bg-warning/20`}>
          <CloudUpload size={12} aria-hidden /> {tf("فواتير موظف موقوف تنتظر أن ترسلها: {n}", { n: toSend })}
        </button>
      )}
      {failed.length > 0 && (
        <button type="button" onClick={open} className={`${chip} bg-destructive/10 text-destructive-ink hover:bg-destructive/20`}>
          <TriangleAlert size={12} aria-hidden /> {tf("ما اتسجّلتش، شوف السبب: {n}", { n: failed.length })}
        </button>
      )}
    </>
  );
}

/** Colleagues who sold on this device and can't sign in to send it, their access being stopped, for whoever may
 * send it instead: who approves at the counter. */
export function useStoppedSellers(): { id: string; full_name: string }[] {
  const { others } = useSaleQueue();
  const may = useAuth((s) => !!s.user?.is_manager || s.can("supervise"));
  const reachable = useConnection((s) => s.reachable);
  const ids = [...new Set(others.map((s) => s.user_id!))].sort();
  const stopped = useQuery({
    queryKey: ["stopped-cashiers", ids],
    queryFn: () => api.get<{ id: string; full_name: string }[]>(`/shifts/stopped-cashiers?${ids.map((id) => `ids=${id}`).join("&")}`),
    enabled: may && reachable && ids.length > 0,
    retry: false,
  });
  return may && ids.length ? stopped.data ?? [] : [];
}

/** `mine`: the reader's to send, theirs or a stopped colleague's. */
function SavedSale({ sale, mine, onDiscard }: { sale: QueuedSale; mine: boolean; onDiscard: () => void }) {
  const { t, tf, named } = useErpText();
  const print = useTemporaryReceipt();
  const s = sale.summary;
  const me = useAuth((a) => a.user?.id);
  const theirs = !!sale.user_id && sale.user_id !== me;
  const state = !mine ? tf("تُرسل عندما يدخل {name} بحسابه على هذا الجهاز", { name: sale.user_name ?? "—" })
    : sale.status === "failed" ? t("ما اتسجّلتش")
      : sale.needs_renewal ? t("محفوظة على الجهاز، وتُرسل بعد تجديد الاشتراك")
      : sale.needs_shift ? t(theirs ? "لا توجد له وردية مفتوحة تُسجَّل فيها" : "تنتظر وردية مفتوحة: افتح وردية لتُرسل فيها") : t(theirs ? "محفوظة على الجهاز، ولم تُرسل بعد" : "محفوظة على الجهاز ده، وهتتبعت لما النت يرجع");
  return (
    <li className="precision-surface flex flex-col gap-2 rounded-xl p-3 text-xs">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-bold">{state}</p>
          <p className="mt-0.5 text-[11px] text-muted-foreground"><bdi className="num">{temporaryNumber(sale.id)}</bdi> · {dateTime(sale.savedAt)}{s?.customer ? ` · ${s.customer}` : ""}</p>
        </div>
        {s && <Money value={Number(s.total)} className="shrink-0 text-sm font-bold" />}
      </div>
      {s && <p className="line-clamp-2 text-muted-foreground">{s.lines.map((l) => `${l.name} × ${qty(l.qty)}`).join(t("، "))}</p>}
      {sale.error && <p className="font-medium text-destructive-ink">{tf("السبب: {why}", { why: named(sale.error, sale.error_en) })}</p>}
      {mine && sale.status === "failed" && <p className="text-muted-foreground">{t("صلّح السبب ده وبعدها دوس «إعادة الإرسال». لو محتاج صلاحية مش عندك، نادي المدير قبل ما تحذفها.")}</p>}
      {mine && sale.status === "failed" && (
        <div className="flex gap-2">
          <Button variant="outline" className="h-9 pointer-coarse:h-11 text-xs" onClick={async () => { sound.click(); await retrySale(sale); void sendWaiting(theirs ? sale.user_id : undefined); }}>{t("إعادة الإرسال")}</Button>
          <Button variant="ghost" className="h-9 pointer-coarse:h-11 text-xs text-destructive-ink" onClick={onDiscard}>{t("حذفها من الجهاز")}</Button>
        </div>
      )}
      {sale.status === "waiting" && !!sale.receipt && print && (
        <Button variant="outline" className="h-9 pointer-coarse:h-11 self-start text-xs" onClick={() => { sound.click(); print(sale.id, sale.receipt as Sold); }}>
          <Printer size={14} aria-hidden /> {t("طباعة إيصال مؤقت")}
        </Button>
      )}
    </li>
  );
}

export function SavedSalesDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t, tf } = useErpText();
  const stopped = useStoppedSellers();
  const { mine, waiting, failed, others, sending } = useSaleQueue();
  const reachable = useConnection((s) => s.reachable);
  const [discarding, setDiscarding] = useState<QueuedSale | null>(null);
  const rows = [...failed, ...waiting];
  const colleagues = others.filter((s) => !stopped.some((u) => u.id === s.user_id)); // who send their own
  return (
    <>
      <Modal open={open && !discarding} onClose={onClose} title={t("فواتير محفوظة على الجهاز ده")}>
        <div className="flex flex-col gap-3">
          {!mine.length && !others.length && (
            <p className="p-6 text-center text-xs text-muted-foreground">{t("كل الفواتير أُرسلت، ولا شيء محفوظ على الجهاز.")}</p>
          )}
          {failed.length > 0 && (
            <p className="text-xs text-muted-foreground">{t("عالج السبب (مع المدير إن لزم) ثم أعد الإرسال. الفاتورة المحذوفة لا تُسجَّل في المبيعات ولا تُخصم من المخزون.")}</p>
          )}
          {rows.length + colleagues.length > 0 && (
            <ul className="flex max-h-[50vh] flex-col gap-2 overflow-y-auto">
              {rows.map((s) => <SavedSale key={s.id} sale={s} mine onDiscard={() => setDiscarding(s)} />)}
              {colleagues.map((s) => <SavedSale key={s.id} sale={s} mine={false} onDiscard={() => undefined} />)}
            </ul>
          )}
          {waiting.length > 0 && (
            <Button className="tactile-btn w-full pointer-coarse:h-12" disabled={sending || !reachable} onClick={() => void sendWaiting()}>
              {sending ? <Spinner /> : reachable ? t("إرسال الآن") : t("هتتبعت لما النت يرجع")}
            </Button>
          )}
          {stopped.map((u) => {
            const theirs = others.filter((s) => s.user_id === u.id);
            const n = theirs.filter((s) => s.status === "waiting").length;
            const shiftless = theirs.some((s) => s.status === "waiting" && s.needs_shift);
            return (
              <section key={u.id} className="flex flex-col gap-2 border-line not-first:border-t not-first:pt-3">
                <p className="text-xs leading-5">{tf("دخول {name} متوقف. أرسل فواتيره أنت، وتُسجَّل باسمه.", { name: `\u2068${u.full_name}\u2069` })}</p>
                <ul className="flex max-h-[40vh] flex-col gap-2 overflow-y-auto">
                  {theirs.map((s) => <SavedSale key={s.id} sale={s} mine onDiscard={() => setDiscarding(s)} />)}
                </ul>
                {shiftless && (
                  <p className="text-xs leading-5 text-warning-ink">{t("ورديته أُغلقت قبل هذه الفواتير، فتُفتح باسمه وردية جديدة تُسجَّل فيها. بعد الإرسال عُدّ نقديتها وأغلقها من الورديات.")}</p>
                )}
                {n > 0 && (
                  <Button className="tactile-btn w-full pointer-coarse:h-12" disabled={sending || !reachable} onClick={() => void (shiftless ? sendInNewShift : sendWaiting)(u.id)}>
                    {sending ? <Spinner /> : tf(shiftless ? "فتح وردية له وإرسال فواتيره ({n})" : "إرسال فواتير {name} ({n})", { name: `\u2068${u.full_name}\u2069`, n })}
                  </Button>
                )}
              </section>
            );
          })}
        </div>
      </Modal>
      <ConfirmDialog
        open={!!discarding}
        onClose={() => setDiscarding(null)}
        onConfirm={() => { if (discarding) void discardSale(discarding.id); setDiscarding(null); }}
        title={t("حذف فاتورة لم تُسجَّل")}
        message={t("لن تظهر هذه البيعة في المبيعات أو الدرج أو المخزون. احذفها فقط إذا ألغيت البيع أو سجّلته من جديد.")}
        confirmLabel={t("حذفها من الجهاز")}
      />
    </>
  );
}

/** A branch's sales still on this device: their cash isn't in the shift's expected amount yet. The reader's, or
 * `cashierId`'s when a manager closes a colleague's shift; `sends`: the reader can send them. */
export function useUnsentSales(warehouseId: string | null | undefined, cashierId?: string | null) {
  const { mine, others } = useSaleQueue();
  const me = useAuth((s) => s.user?.id);
  const stopped = useStoppedSellers();
  const theirs = !!cashierId && cashierId !== me;
  const sales = theirs ? others.filter((s) => s.user_id === cashierId) : mine;
  const waiting = sales.filter((s) => s.status === "waiting"), failed = sales.filter((s) => s.status === "failed");
  const here = (s: QueuedSale) => s.payload.warehouse_id === warehouseId;
  const sends = !theirs || stopped.some((u) => u.id === cashierId);
  // One that waits for the renewal can't be sent first: like a refused one, it doesn't keep the shift open.
  return { sends, unsent: waiting.filter((s) => here(s) && !s.needs_renewal), later: waiting.filter((s) => here(s) && s.needs_renewal), refused: failed.filter(here) };
}

/** In the dialogs that close a shift: what to do about them first. */
export function UnsentNotice({ warehouseId, cashierId }: { warehouseId: string | null | undefined; cashierId?: string | null }) {
  const { t, tf } = useErpText();
  const { sends, unsent, later, refused } = useUnsentSales(warehouseId, cashierId);
  const me = useAuth((s) => s.user?.id);
  const { sending } = useSaleQueue();
  if (!unsent.length && !later.length && !refused.length) return null;
  const cash = (sales: QueuedSale[]) => moneyEGP(sales.reduce((s, x) => s.plus(D(x.summary?.cash)), D(0)));
  return (
    <div role="alert" className="flex flex-col gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs leading-5 text-warning-ink">
      {unsent.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="min-w-0 flex-1">{tf(sends
            ? "على هذا الجهاز فواتير لم تُرسل بعد ({n})، نقديتها {cash}. أرسلها أولًا، وإلا ظهرت زيادة في الدرج."
            : "على هذا الجهاز فواتير لم تُرسل بعد ({n})، ونقديتها {cash} غير محسوبة في المتوقع.", { n: unsent.length, cash: cash(unsent) })}</p>
          {sends ? (
            <Button type="button" variant="outline" className="h-9 pointer-coarse:h-11 text-xs" disabled={sending}
                    onClick={() => void sendWaiting(cashierId && cashierId !== me ? cashierId : undefined)}>
              {sending ? <Spinner /> : t("إرسال الآن")}
            </Button>
          ) : <p>{tf("تُرسل عندما يدخل {name} بحسابه على هذا الجهاز", { name: unsent[0].user_name ?? "—" })}</p>}
        </div>
      )}
      {later.length > 0 && (
        <p>{tf("على هذا الجهاز فواتير تُرسل بعد تجديد الاشتراك ({n})، ونقديتها {cash} غير محسوبة في المتوقع.", { n: later.length, cash: cash(later) })}</p>
      )}
      {refused.length > 0 && (
        <p>{tf("على الجهاز ده فواتير ما اتسجّلتش ({n})، ونقديتها {cash} غير محسوبة في المتوقع. راجعها من نقطة البيع قبل الإغلاق.", { n: refused.length, cash: cash(refused) })}</p>
      )}
    </div>
  );
}
