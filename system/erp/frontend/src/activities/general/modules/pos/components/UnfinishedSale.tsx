import { useEffect, useState } from "react";
import { Check, CloudUpload, TriangleAlert } from "lucide-react";
import { Button, Modal, Spinner } from "@/components/ui";
import { D, dateTime, moneyEGP, qty } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useBarcodeReader } from "@app/lib/barcodeReader";
import { useConnection } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import { paidNow, type Sent } from "@app/lib/alreadyRecorded";
import { type QueuedSale, takeBack } from "@app/lib/offline";
import { refreshQueue, sendWaiting, tellBackInCart, told } from "@app/lib/saleSync";
import { useAuth } from "@/stores/auth";
import { forgetCart } from "../openCart";
import { KeptOtherwise } from "./AlreadyRecorded";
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
  const { t, named } = useErpText();
  const userId = useAuth((s) => s.user?.id);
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
  useBarcodeReader(() => sound.error(), { enabled: !!sale });

  async function ok() {
    if (!sale || checking) return;
    sound.click();
    if (userId) forgetCart(userId, sale.id);
    if (sale.status !== "failed") return told(sale.id);
    const back = await takeBack(sale.id);
    if (back) {
      onBack(back);
      void tellBackInCart(back).catch(() => undefined);
    }
    await refreshQueue();
  }

  const s = sale?.summary;
  const title = checking ? t("بنتأكد من آخر بيعة") : sale?.status === "recorded" ? t("البيعة اتسجّلت")
    : sale?.status === "failed" ? t("البيعة ما اتسجّلتش") : t("البيعة محفوظة على الجهاز ده");
  return (
    <Modal open={!!sale} onClose={() => void ok()} title={title} mustRead>
      {sale && (
        <div className="space-y-4 py-2 text-center">
          <div className={`mx-auto grid size-12 place-items-center rounded-full ${sale.status === "failed" ? "bg-destructive/10 text-destructive-ink" : "bg-primary/10 text-primary"}`}>
            {checking ? <Spinner /> : sale.status === "recorded" ? <Check size={24} aria-hidden /> : sale.status === "failed" ? <TriangleAlert size={24} aria-hidden /> : <CloudUpload size={24} aria-hidden />}
          </div>
          <p role="status" className="text-base leading-7">
            {checking ? t("ما تسجّلهاش تاني لحد ما رقمها يظهر.")
              : sale.status === "recorded" ? <>{t("رقمها")} <strong className="num whitespace-nowrap">{sale.recorded?.invoice_number}</strong>{t("، ما تسجّلهاش تاني.")}</>
                : sale.status === "failed" ? named(sale.error ?? "", sale.error_en)
                  : sale.needs_renewal ? t("هتتبعت بعد تجديد الاشتراك، ما تسجّلهاش تاني.")
                  : sale.needs_shift ? t("هتتبعت لما تفتح وردية، ما تسجّلهاش تاني.")
                    : t("لسه ما اتبعتتش وهتتبعت لوحدها، ما تسجّلهاش تاني.")}
          </p>
          {s && sale.status === "recorded" && sale.recorded?.before && <KeptOtherwise before={sale.recorded.before} kept={paidNow(sale.payload as unknown as Sent, D(s.total))} customer={s.customer} />}
          {s && (
            <div className="space-y-1 text-xs text-muted-foreground">
              <p><span className="num font-bold text-foreground">{moneyEGP(s.total)}</span>{s.customer ? ` · ${s.customer}` : ""} · {dateTime(sale.savedAt)}</p>
              <p className="line-clamp-2">{s.lines.map((l) => `${l.name} × ${qty(l.qty)}`).join(t("، "))}</p>
            </div>
          )}
          {!checking && (
            <div className="flex gap-2">
              <Button autoFocus className="tactile-btn h-11 flex-1 font-bold" onClick={() => void ok()}>
                {sale.status === "failed" ? t("رجّع الأصناف للسلة") : t("فهمت")}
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
