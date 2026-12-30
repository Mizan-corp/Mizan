import { Pause, Percent, User } from "lucide-react";
import type { ReactNode } from "react";

import { signedMoney } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import type { Till } from "../../hooks/useTill";
import { Amount } from "../Amount";
import { CustomerPick } from "../CustomerPick";
import { WHOLE_SALE } from "../DiscountControl";
import { MissedCodes } from "../MissedCodes";
import { Name } from "../Name";
import { NoBranch } from "../NoBranch";
import { ConnectionNotice } from "../SavedSales";
import { Ended } from "./Ended";
import { LinePad } from "./LinePad";
import { Nothing } from "./Nothing";
import { Paying, Sums } from "./PaySide";
import { SaleLine, TopBar, TouchSearch, TouchSheets, useTouch } from "./Phone";
import { SaleDone } from "./SaleDone";
import { Hits } from "./ScanBox";
import { TillSheet } from "./TillSheet";
import { TILL_WORDS } from "../../tillStrings";

/** An upright tablet, held in two hands: the keypad under one, paying under the other, and the sale above both. */
export function Tablet({ till }: { till: Till }) {
  const { t } = useErpText(TILL_WORDS);
  const { cart, total, sums, saleDiscount, discounts, ended, gate, payOpen, setPayOpen, paying, sheet, setSheet, selectedId, setSelectedId, customer } = till;
  const touch = useTouch(till), { finding, sold, closed, pay } = touch;
  const chosen = cart.find((x) => x.product.id === selectedId) ?? cart.at(-1);
  const charging = payOpen && !closed && cart.length > 0;
  const row = (icon: ReactNode, name: ReactNode, end: ReactNode, press: () => void, off = false) => (
    <button type="button" disabled={off} onClick={press} className="flex min-h-13 w-full items-center gap-3 border-b border-line text-start font-semibold disabled:opacity-40">{icon}<span className="min-w-0 flex-1">{name}</span>{end}</button>
  );
  return (
    <div className="flex h-full min-h-0 flex-col bg-background text-base">
      <TopBar till={till} />
      <div className="flex-none px-3 pt-2 empty:hidden"><ConnectionNotice syncedAt={till.kept.data?.at} /></div>

      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto bg-card" inert={paying}>
        {till.noBranch ? <div className="p-5"><NoBranch title="نقطة البيع" /></div>
          : ended ? <div className="p-5"><Ended till={till} /></div>
            : finding && till.search.trim() ? <Hits finder={touch.finder} till={till} up className="mt-auto" />
              : !cart.length ? <Nothing till={till} />
                : <ul ref={touch.lines} aria-label={t("الفاتورة")}>{cart.map((i, at) => <SaleLine key={i.product.id} till={till} i={i} at={at} on={i === chosen} onOpen={() => { setSelectedId(i.product.id); setPayOpen(false); }} />)}</ul>}
      </main>

      {!ended && !till.noBranch && (
        <footer className="flex-none space-y-3 border-t border-line px-4 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))]">
          <MissedCodes codes={till.missed} onPick={till.answerMissed} onSeen={(code) => till.setMissed((m) => m.filter((x) => x.code !== code))} />
          <TouchSearch till={till} touch={touch} />
          {/* While paying, a shop with many ways to pay takes room from the invoice above, so all of them are in sight. */}
          <div className={`flex flex-col bg-background ${charging ? "min-h-122 max-h-[calc(100svh-18rem)]" : "h-122"}`}>
            {charging ? <Paying till={till} onBack={() => { if (!paying) setPayOpen(false); }} onCharged={touch.setCharged} /> : (
              <div className="grid min-h-0 flex-1 grid-cols-2 gap-5">
                <LinePad key={chosen?.product.id ?? ""} till={till} i={chosen} />
                {sold ? <div className="flex min-h-0 flex-col overflow-y-auto"><SaleDone till={till} charged={touch.charged} /></div> : (
                  <div className="flex min-h-0 flex-col">
                    {row(<User className="size-5 shrink-0" aria-hidden />, customer ? <Name>{customer.name}</Name> : t("عميل نقدي"), <span className="shrink-0 text-primary">{t(customer ? "غيّر" : "اختار")}</span>, () => setSheet("customer"))}
                    {(discounts || saleDiscount) && row(<Percent className="size-5 shrink-0" aria-hidden />, t("خصم على الفاتورة"), sums.whole.gt(0) && <span className="num shrink-0 text-success-ink">{signedMoney("−", sums.whole)}{saleDiscount?.kind === "percent" && ` (${saleDiscount.value}%)`}</span>, () => setSheet(WHOLE_SALE), !cart.length)}
                    {row(<Pause className="size-5 shrink-0" aria-hidden />, t("علّق الفاتورة"), null, () => till.start("hold"), !cart.length)}
                    <div className="mt-auto"><Sums till={till} bare whole={false} /></div>
                    <p className="flex items-baseline justify-between gap-3 pt-1 pb-2.5"><span className="text-lg font-semibold">{t("المطلوب")}</span><Amount v={total} className="text-4xl" /></p>
                    <button type="button" disabled={!closed && (!cart.length || !gate.canPay)} onClick={pay}
                      className="grid min-h-18 flex-none place-items-center rounded-xl bg-primary text-xl font-bold text-primary-foreground disabled:bg-muted disabled:text-muted-foreground">{t(closed ? "افتح الوردية" : "ادفع")}</button>
                  </div>
                )}
              </div>
            )}
          </div>
        </footer>
      )}

      <TouchSheets till={till} touch={touch} pay={closed} />
      <TillSheet open={sheet === "customer"} onClose={() => setSheet(null)} title={t("اختار العميل")}>
        <CustomerPick customers={till.customers.data} failed={till.customers.error?.message} onRetry={() => till.customers.refetch()} picked={customer?.id ?? null}
          onPick={(c) => { till.setCustomerId(c?.id ?? ""); setSheet(null); }} />
      </TillSheet>
    </div>
  );
}
