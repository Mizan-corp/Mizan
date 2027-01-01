import { ArrowRight } from "lucide-react";
import { type ReactNode, useState } from "react";

import { Kbd } from "@/components/kit/kbd";
import { money, signedMoney } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import { PrescriptionPanel } from "@activities/pharmacy/variants/pos";
import type { Till } from "../../hooks/useTill";
import { Amount } from "../Amount";
import { DiscountControl, WHOLE_SALE } from "../DiscountControl";
import { type PayBill, PaymentPanel } from "../PaymentPanel";
import { CASH } from "../../paying";
import { OpenShift } from "./OpenShift";
import { type Charged, SaleDone } from "./SaleDone";
import { TILL_WORDS } from "../../tillStrings";

/** Beside the sale: taking the money for it, what stops that, or what the last one came to. */
export function PaySide({ till }: { till: Till }) {
  const [charged, setCharged] = useState<Charged | null>(null);
  const done = !till.cart.length && !!(till.saleDone || till.savedSale);
  return (<>
    {done && <SaleDone till={till} charged={charged} />}
    {/* Under what the last sale came to as well: it hears an F2 that comes before the next sale's first scan has its answer. */}
    {!till.ended && <div className={done ? "hidden" : "contents bg-inherit"}><Paying till={till} beside onCharged={setCharged} /></div>}
  </>);
}

/** `beside`: the sale is in sight, with its own keys. `onBack`: in the place where the lines are changed (a tablet), and back to that. */
export function Paying({ till, beside = false, onBack, onCharged }: { till: Till; beside?: boolean; onBack?: () => void; onCharged: (charged: Charged) => void }) {
  const { t } = useErpText();
  const { cart, sums, total, saleDiscount, setSaleDiscount, customer, setCustomerId, warehouseId, billNo, save, shiftMissing, settings, barcodeRef, paidBy, setPaidBy } = till;
  const [opening, setOpening] = useState(false);
  const above = onBack ? (
    <button type="button" onClick={onBack} className="flex min-h-11 items-center gap-1.5 self-start font-semibold text-primary"><ArrowRight className="size-4.5 ltr:rotate-180" aria-hidden />{t("ارجع للأصناف")}</button>
  ) : <Sums till={till} bare={!beside} />;
  if (shiftMissing && (settings.requireActiveShift || opening)) {
    return (<>
      {above}
      {(beside || !!cart.length) && <p className="mb-6 flex items-baseline justify-between gap-3 pt-3"><span className="text-lg font-semibold">{t("المطلوب")}</span><Amount v={total} className="text-5xl leading-tight" /></p>}
      <OpenShift till={till} onBack={settings.requireActiveShift ? undefined : () => setOpening(false)} />
    </>);
  }

  const bill: PayBill = {
    key: String(billNo), warehouseId, customer, total: total.toFixed(2), discount: saleDiscount, setDiscount: setSaleDiscount,
    lines: cart.map((i, at) => ({ id: i.product.id, name: i.product.name, qty: i.qty, amount: sums.lines[at].amount.toFixed(2), off: sums.lines[at].off.toFixed(2) })),
  };
  // Amounts typed for another total aren't this one's; the way it is paid is.
  const start = paidBy && (paidBy.total === bill.total ? paidBy.choice : { ...CASH, way: paidBy.choice.way, walletId: paidBy.choice.walletId, bankId: paidBy.choice.bankId });
  return (
    <PaymentPanel
      key={billNo} bill={bill} above={above} headed={!beside} columns={!!onBack} beside={beside} hotkeys={till.payOpen || !till.dialogOpen} blocked={till.rxMissing} waiting={till.scans.waiting} stop={till.tooFew} ready={(go) => till.start({ go: till.tooFew ? till.sellable : go })} start={start} onChoice={(choice) => setPaidBy({ choice, total: bill.total })}
      onCustomer={(id) => { setCustomerId(id ?? ""); if (beside) barcodeRef.current?.focus(); }}
      save={(payment) => {
        onCharged({ payment: { ...payment, buyer: undefined }, total: bill.total, customer: till.customers.data?.find((c) => c.id === payment.customerId)?.name ?? null });
        return save(payment);
      }}
      onSaved={() => undefined /* SaleDone says it, from the till's own state */}
    >
      {shiftMissing && till.canOpenShift && <button type="button" onClick={() => setOpening(true)} className="min-h-11 self-start font-semibold text-primary hover:underline">{t("افتح وردية")}</button>}
      {till.pharmacy && <PrescriptionPanel fields={till.profile.data?.fields.sale ?? []} value={till.rx} onChange={till.setRx} needs={till.rxNeeds} asked={till.rxAsked} />}
    </PaymentPanel>
  );
}

/** What was taken off, and VAT, above what is to be paid. `bare`: the discount on the sale is given elsewhere;
 * `whole`: and is written here. */
export function Sums({ till, bare, whole = true }: { till: Till; bare: boolean; whole?: boolean }) {
  const { t } = useErpText(TILL_WORDS);
  const { cart, sums, vat, vatTotals, saleDiscount, setSaleDiscount, discounts, maxDiscount, barcodeRef } = till;
  const lineOff = sums.before.minus(sums.goods);
  const line = (name: string, value: ReactNode) => <p className="flex min-h-7.5 items-center justify-between text-muted-foreground"><span>{name}</span>{value}</p>;
  const taxed = !!vat.data?.vat_registered && !!cart.length;
  if (sums.off.isZero() && !taxed && (bare || !discounts || !cart.length)) return null;
  return (
    <div className="border-b border-line pb-1">
      {sums.off.gt(0) && line(t("قبل الخصم"), <span className="num">{money(sums.before)}</span>)}
      {lineOff.gt(0) && line(t("خصم على أصناف"), <span className="num font-semibold text-success-ink">{signedMoney("−", lineOff)}</span>)}
      {bare ? whole && sums.whole.gt(0) && line(t("خصم على الفاتورة"), <span className="num font-semibold text-success-ink">{signedMoney("−", sums.whole)}</span>) : (discounts || saleDiscount) && !!cart.length && (
        <div className="group/off flex min-h-11 items-center justify-between gap-2 has-data-[discount-open]:min-h-13">
          <span className="hidden font-semibold group-has-data-[discount-open]/off:inline">{t("خصم على الفاتورة")}</span>
          <DiscountControl what={WHOLE_SALE} name={t("الفاتورة كلها")} of={sums.goods} value={saleDiscount} max={maxDiscount} onSet={setSaleDiscount} onDone={() => barcodeRef.current?.focus()}
            className="flex min-h-11 w-full items-center justify-between gap-3 font-semibold text-primary hover:underline"
            face={(off) => off.gt(0)
              ? <><span>{t("خصم على الفاتورة")}{saleDiscount?.kind === "percent" && <span className="num ms-1.5">{saleDiscount.value}%</span>}</span><span className="num text-success-ink">{signedMoney("−", off)}</span></>
              : <><span>{t("ضيف خصم على الفاتورة")}</span><span className="flex gap-1"><Kbd>/</Kbd><Kbd>/</Kbd></span></>} />
        </div>
      )}
      {taxed && line(t(vat.data!.prices_include_vat ? "منها ضريبة القيمة المضافة" : "ضريبة القيمة المضافة"), <span className="num">{vat.data!.prices_include_vat ? money(vatTotals.tax) : signedMoney("+", vatTotals.tax)}</span>)}
    </div>
  );
}
