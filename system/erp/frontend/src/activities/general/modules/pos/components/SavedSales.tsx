// Sales saved on this device: the notice that there is no connection, the counts in the till's
// ribbon, and the list with what each one waits for or why it was refused.
import { useState } from "react";
import { CloudOff, CloudUpload, TriangleAlert } from "lucide-react";
import { Button, ConfirmDialog, Modal, Spinner } from "@/components/ui";
import { D, dateTime, formatTime, money, qty } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useConnection } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import type { QueuedSale } from "@app/lib/offline";
import { discardSale, retrySale, sendWaiting, useDeviceKeeps, useSaleQueue } from "@app/lib/saleSync";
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
          <strong>{t("هذا الجهاز لا يحفظ الفواتير (المساحة ممتلئة، أو نافذة خاصة).")}</strong>{" "}
          {reachable ? t("لا تغلق الصفحة قبل أن يظهر رقم الفاتورة، ولا بيع إذا انقطع الاتصال.") : t("لا يوجد اتصال أيضًا، فلا بيع حتى يعود.")}
        </p>
      </div>
    );
  }
  if (reachable) return null;
  return (
    <div role="status" className="flex items-start gap-2 rounded-xl border border-warning/40 bg-warning/10 px-3 py-2.5 text-xs text-warning-ink">
      <CloudOff className="mt-0.5 size-4 shrink-0" aria-hidden />
      <p className="leading-5">
        <strong>{t("لا يوجد اتصال، والبيع مستمر.")}</strong>{" "}
        {t("الفواتير تُحفظ على هذا الجهاز وتُرسل وحدها عند عودة الاتصال.")}
        {syncedAt && <> {tf("الأسعار والمخزون كما كانت الساعة {time}.", { time: formatTime(syncedAt) })}</>}
      </p>
    </div>
  );
}

export function SavedSalesChips({ onOpen }: { onOpen: () => void }) {
  const { tf } = useErpText();
  const { waiting, failed, others } = useSaleQueue();
  const chip = "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 pointer-coarse:min-h-11 pointer-coarse:px-4 text-[11px] font-bold transition";
  const open = () => { sound.click(); onOpen(); };
  return (
    <>
      {waiting.length + others.length > 0 && (
        <button type="button" onClick={open} className={`${chip} bg-primary/10 text-primary hover:bg-primary/20`}>
          <CloudUpload size={12} aria-hidden /> {tf("محفوظة على الجهاز وستُرسل: {n}", { n: waiting.length + others.length })}
        </button>
      )}
      {failed.length > 0 && (
        <button type="button" onClick={open} className={`${chip} bg-destructive/10 text-destructive-ink hover:bg-destructive/20`}>
          <TriangleAlert size={12} aria-hidden /> {tf("لم تُقبل وتحتاج مراجعة: {n}", { n: failed.length })}
        </button>
      )}
    </>
  );
}

function SavedSale({ sale, mine, onDiscard }: { sale: QueuedSale; mine: boolean; onDiscard: () => void }) {
  const { t, tf, named } = useErpText();
  const s = sale.summary;
  const state = !mine ? tf("تُرسل عندما يدخل {name} بحسابه على هذا الجهاز", { name: sale.user_name ?? "—" })
    : sale.status === "failed" ? t("لم يقبلها الخادم")
      : sale.needs_renewal ? t("محفوظة على الجهاز، وتُرسل بعد تجديد الاشتراك")
      : sale.needs_shift ? t("تنتظر وردية مفتوحة: افتح وردية لتُرسل فيها") : t("محفوظة على الجهاز، وتُرسل عند عودة الاتصال");
  return (
    <li className="precision-surface flex flex-col gap-2 rounded-xl p-3 text-xs">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-bold">{state}</p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">{dateTime(sale.savedAt)}{s?.customer ? ` · ${s.customer}` : ""}</p>
        </div>
        {s && <span className="num shrink-0 font-mono text-sm font-bold">{money(s.total)}</span>}
      </div>
      {s && <p className="line-clamp-2 text-muted-foreground">{s.lines.map((l) => `${l.name} × ${qty(l.qty)}`).join(t("، "))}</p>}
      {sale.error && <p className="font-medium text-destructive-ink">{tf("السبب: {why}", { why: named(sale.error, sale.error_en) })}</p>}
      {mine && sale.status === "failed" && (
        <div className="flex gap-2">
          <Button variant="outline" className="h-9 pointer-coarse:h-11 text-xs" onClick={async () => { sound.click(); await retrySale(sale); void sendWaiting(); }}>{t("إعادة الإرسال")}</Button>
          <Button variant="ghost" className="h-9 pointer-coarse:h-11 text-xs text-destructive-ink" onClick={onDiscard}>{t("حذفها من الجهاز")}</Button>
        </div>
      )}
    </li>
  );
}

export function SavedSalesDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useErpText();
  const { mine, waiting, failed, others, sending } = useSaleQueue();
  const reachable = useConnection((s) => s.reachable);
  const [discarding, setDiscarding] = useState<QueuedSale | null>(null);
  const rows = [...failed, ...waiting];
  return (
    <>
      <Modal open={open && !discarding} onClose={onClose} title={t("فواتير محفوظة على هذا الجهاز")}>
        <div className="flex flex-col gap-3">
          {!mine.length && !others.length && (
            <p className="p-6 text-center text-xs text-muted-foreground">{t("كل الفواتير أُرسلت، ولا شيء محفوظ على الجهاز.")}</p>
          )}
          {failed.length > 0 && (
            <p className="text-xs text-muted-foreground">{t("عالج السبب (مع المدير إن لزم) ثم أعد الإرسال. الفاتورة المحذوفة لا تُسجَّل في المبيعات ولا تُخصم من المخزون.")}</p>
          )}
          <ul className="flex max-h-[50vh] flex-col gap-2 overflow-y-auto">
            {rows.map((s) => <SavedSale key={s.id} sale={s} mine onDiscard={() => setDiscarding(s)} />)}
            {others.map((s) => <SavedSale key={s.id} sale={s} mine={false} onDiscard={() => undefined} />)}
          </ul>
          {waiting.length > 0 && (
            <Button className="tactile-btn w-full pointer-coarse:h-12" disabled={sending || !reachable} onClick={() => void sendWaiting()}>
              {sending ? <Spinner /> : reachable ? t("إرسال الآن") : t("تُرسل عند عودة الاتصال")}
            </Button>
          )}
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

/** A branch's sales still on this device: their cash isn't in the shift's expected amount yet. */
export function useUnsentSales(warehouseId: string | null | undefined) {
  const { waiting, failed } = useSaleQueue();
  const here = (s: QueuedSale) => s.payload.warehouse_id === warehouseId;
  // One that waits for the renewal can't be sent first: like a refused one, it doesn't keep the shift open.
  return { unsent: waiting.filter((s) => here(s) && !s.needs_renewal), later: waiting.filter((s) => here(s) && s.needs_renewal), refused: failed.filter(here) };
}

/** In the dialogs that close a shift: what to do about them first. */
export function UnsentNotice({ warehouseId }: { warehouseId: string | null | undefined }) {
  const { t, tf } = useErpText();
  const { unsent, later, refused } = useUnsentSales(warehouseId);
  const { sending } = useSaleQueue();
  if (!unsent.length && !later.length && !refused.length) return null;
  const cash = (sales: QueuedSale[]) => money(sales.reduce((s, x) => s.plus(D(x.summary?.cash)), D(0)));
  return (
    <div role="alert" className="flex flex-col gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs leading-5 text-warning-ink">
      {unsent.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="min-w-0 flex-1">{tf("على هذا الجهاز فواتير لم تُرسل بعد ({n}). أرسلها أولًا، وإلا ظهرت نقديتها زيادة في الدرج.", { n: unsent.length })}</p>
          <Button type="button" variant="outline" className="h-9 pointer-coarse:h-11 text-xs" disabled={sending} onClick={() => void sendWaiting()}>
            {sending ? <Spinner /> : t("إرسال الآن")}
          </Button>
        </div>
      )}
      {later.length > 0 && (
        <p>{tf("على هذا الجهاز فواتير تُرسل بعد تجديد الاشتراك ({n})، ونقديتها {cash} غير محسوبة في المتوقع.", { n: later.length, cash: cash(later) })}</p>
      )}
      {refused.length > 0 && (
        <p>{tf("على هذا الجهاز فواتير لم يقبلها الخادم ({n})، ونقديتها {cash} غير محسوبة في المتوقع. راجعها من نقطة البيع قبل الإغلاق.", { n: refused.length, cash: cash(refused) })}</p>
      )}
    </div>
  );
}
