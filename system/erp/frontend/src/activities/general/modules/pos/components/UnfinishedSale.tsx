import { useEffect, useState } from "react";
import { Check, CloudUpload, TriangleAlert } from "lucide-react";
import { Button, Modal, Spinner } from "@/components/ui";
import { dateTime, money, qty } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useConnection } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import { type QueuedSale, takeBack } from "@app/lib/offline";
import { refreshQueue, sendWaiting, told } from "@app/lib/saleSync";
import { useBarcodeScanner } from "../hooks/useBarcodeScanner";
import "../posStrings";

/** A line can hang without failing: the cashier doesn't wait for it longer than this. */
const ANSWER_MS = 8000;

/** A sale whose page went away while it was being recorded. It stands in front of the till until the
 * cashier has read what became of it, so that he doesn't ring it up again: recorded, with its number;
 * waiting on the device; or refused, and back in the cart. */
export function UnfinishedSale({ sale, onBack, onPrint }: {
  sale: QueuedSale | undefined;
  /** A refused one, to put back in the cart. */
  onBack: (sale: QueuedSale) => void;
  onPrint: (saleId: string) => void;
}) {
  const { t } = useErpText();
  const reachable = useConnection((s) => s.reachable);
  const [asked, setAsked] = useState<string | null>(null);
  const waiting = sale?.status === "waiting";
  const checking = waiting && reachable && asked !== sale.id;

  // Sent now, rather than at the sender's next round.
  useEffect(() => {
    if (!checking) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let gone = false;
    // It goes on being sent meanwhile; an answer that comes later still shows.
    const enough = setTimeout(() => setAsked(sale.id), ANSWER_MS);
    const ask = async () => {
      const r = await sendWaiting();
      if (gone) return;
      if (r && !r.skipped) setAsked(sale.id);
      else timer = setTimeout(() => void ask(), 1000); // someone else is sending
    };
    void ask();
    return () => { gone = true; clearTimeout(timer); clearTimeout(enough); };
  }, [checking, sale?.id]);

  // A scan ends with Enter, which would press the button for him.
  useBarcodeScanner({ enabled: !!sale, playSound: false, onScan: () => sound.error() });

  async function ok() {
    if (!sale || checking) return;
    sound.click();
    if (sale.status !== "failed") return told(sale.id);
    const back = await takeBack(sale.id);
    if (back) onBack(back);
    await refreshQueue();
  }

  const s = sale?.summary;
  const title = checking ? t("نتأكد من آخر بيعة") : sale?.status === "recorded" ? t("البيعة اتسجّلت")
    : sale?.status === "failed" ? t("البيعة لم تُسجَّل") : t("البيعة محفوظة على هذا الجهاز");
  return (
    <Modal open={!!sale} onClose={() => void ok()} title={title} mustRead>
      {sale && (
        <div className="space-y-4 py-2 text-center">
          <div className={`mx-auto grid size-12 place-items-center rounded-full ${sale.status === "failed" ? "bg-destructive/10 text-destructive-ink" : "bg-primary/10 text-primary"}`}>
            {checking ? <Spinner /> : sale.status === "recorded" ? <Check size={24} aria-hidden /> : sale.status === "failed" ? <TriangleAlert size={24} aria-hidden /> : <CloudUpload size={24} aria-hidden />}
          </div>
          <p role="status" className="text-base leading-7">
            {checking ? t("لا تسجّلها مرة أخرى حتى يظهر رقمها.")
              : sale.status === "recorded" ? <>{t("رقمها")} <strong className="num whitespace-nowrap font-mono">{sale.recorded?.invoice_number}</strong>{t("، فلا تسجّلها مرة أخرى.")}</>
                : sale.status === "failed" ? sale.error
                  : sale.needs_renewal ? t("تُرسل بعد تجديد الاشتراك، فلا تسجّلها مرة أخرى.")
                  : sale.needs_shift ? t("تُرسل عندما تفتح وردية، فلا تسجّلها مرة أخرى.")
                    : t("لم تُرسل بعد، وستُرسل وحدها، فلا تسجّلها مرة أخرى.")}
          </p>
          {s && (
            <div className="space-y-1 text-xs text-muted-foreground">
              <p><span className="num font-mono font-bold text-foreground">{money(s.total)}</span>{s.customer ? ` · ${s.customer}` : ""} · {dateTime(sale.savedAt)}</p>
              <p className="line-clamp-2">{s.lines.map((l) => `${l.name} × ${qty(l.qty)}`).join(t("، "))}</p>
            </div>
          )}
          {!checking && (
            <div className="flex gap-2">
              <Button autoFocus className="tactile-btn h-11 flex-1 font-bold" onClick={() => void ok()}>
                {sale.status === "failed" ? t("رجوع الأصناف إلى السلة") : t("فهمت")}
              </Button>
              {sale.recorded && (
                <Button variant="outline" className="tactile-btn h-11 px-4" onClick={() => onPrint(sale.recorded!.id)}>{t("طباعة الإيصال")}</Button>
              )}
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}
