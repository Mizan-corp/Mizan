import { Check, Printer } from "lucide-react";

import { Kbd } from "@/components/kit/kbd";
import { Button } from "@/components/ui";
import { D, money } from "@/lib/format";
import { printReceipt, printSale } from "@app/lib/documents";
import { useErpText } from "@app/lib/erpStrings";
import { useSaleQueue } from "@app/lib/saleSync";
import type { Till } from "../../hooks/useTill";
import { AlreadyRecorded } from "../AlreadyRecorded";
import { asNotes, changeOf } from "../../paying";
import { temporaryNumber } from "../../temporaryReceipt";
import { Amount } from "../Amount";
import type { Payment } from "../PaymentPanel";
import "../../payStrings";
import "../../posStrings";
import { TILL_WORDS } from "../../tillStrings";

/** What was just charged, as it was confirmed: the till's cart is empty by the time this is read. */
export interface Charged { payment: Payment; total: string; customer: string | null }

/** After a sale the change is what the cashier needs, so it is the biggest thing on the screen. `bare`: its buttons are elsewhere. */
export function SaleDone({ till, charged, bare = false }: { till: Till; charged: Charged | null; bare?: boolean }) {
  const { t, tf } = useErpText(TILL_WORDS);
  const { saleDone, savedSale, setSaleDone, setSavedSale, printTemporary } = till;
  const queue = useSaleQueue(), sent = !queue.waiting.length && !queue.failed.length;
  const quotation = saleDone?.status === "quotation";
  const before = saleDone?.before, paid = quotation || before ? null : charged;
  const change = changeOf(paid?.payment.parts ?? []), account = D(paid?.payment.onAccount);
  const got = (paid?.payment.parts ?? []).reduce((s, p) => s.plus(p.received ?? p.amount), D(0));
  const rx = saleDone?.extra?.rx_number;
  return (
    <div role="status" className="flex flex-1 flex-col gap-3">
      {before ? (<>
        <p className="text-lg font-bold text-warning-ink">{t("البيعة دي اتسجّلت قبل كده")}</p>
        <AlreadyRecorded number={saleDone.invoice_number} {...before} wallet={(id) => till.wallets.data?.find((w) => w.id === id)?.name} />
      </>) : <p className="flex flex-wrap items-center gap-2 text-lg font-bold text-success-ink"><Check className="size-5.5" aria-hidden />
        {t(quotation ? "اتحفظ عرض السعر" : "اتباعت")} {saleDone && <bdi dir="ltr" className="num">{saleDone.invoice_number}</bdi>}</p>}
      {paid && (
        <div className="border-y-2 border-foreground py-4">
          <p className="text-lg font-semibold">{account.gt(0) ? tf("اتسجّل على {name}", { name: paid.customer ?? "" }) : change.gt(0) ? t("ادّي العميل") : t("المبلغ كامل")}</p>
          <Amount v={account.gt(0) ? account : change.gt(0) ? change : D(paid.total).minus(paid.payment.rounding)} className="text-6xl leading-tight" />
          {change.gt(0) && <p className="text-xl"><span className="num">{asNotes(change)}</span></p>}
        </div>
      )}
      {paid && change.gt(0) && <p className="text-muted-foreground">{tf("استلمت {got} · الفاتورة {total}", { got: money(got), total: money(paid.total) })}</p>}
      {paid && account.gt(0) && got.gt(0) && <p className="text-muted-foreground">{tf("ودفع {got} من {total}", { got: money(got), total: money(paid.total) })}</p>}
      {savedSale && <p className="flex flex-wrap items-baseline gap-2">{t("الرقم المؤقت")} <bdi dir="ltr" className="num font-bold">{temporaryNumber(savedSale.id)}</bdi></p>}
      {savedSale && <p>{t(sent ? "اتبعتت، ورقمها في «الفواتير»." : "رقمها يظهر لما النت يرجع. ما تسجّلهاش تاني.")}</p>}
      {typeof rx === "string" && <p className="text-muted-foreground">{tf("روشتة {n}", { n: rx })}</p>}
      {!bare && <><div className="flex flex-wrap gap-2 pt-1">
        {saleDone && <Button variant="outline" className="h-12 flex-1 text-base" onClick={() => (quotation ? printSale(saleDone.id) : printReceipt(saleDone.id))}>
          <Printer className="size-5" aria-hidden />{t(quotation ? "اطبع عرض السعر" : "اطبع الإيصال")}{!quotation && <Kbd>F7</Kbd>}</Button>}
        {savedSale && printTemporary && <Button variant="outline" className="h-12 flex-1 text-base" onClick={() => printTemporary(savedSale.id, savedSale.receipt)}>
          <Printer className="size-5" aria-hidden />{t("طباعة إيصال مؤقت")}</Button>}
        <Button className="h-12 flex-1 text-base" onClick={() => { setSaleDone(null); setSavedSale(null); }}>{t("بيعة جديدة")}</Button>
      </div>
      {!before && <p className="text-sm text-muted-foreground">{t("أو امسح أول صنف للعميل اللي بعده.")}</p>}</>}
    </div>
  );
}
