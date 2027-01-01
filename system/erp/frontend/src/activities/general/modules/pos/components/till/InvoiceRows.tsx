import { Minus, Plus, X } from "lucide-react";
import { useEffect, useRef } from "react";

import { D, money, qty as fq, signedMoney } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useErpText } from "@app/lib/erpStrings";
import { DrugInfo, UndatedNote } from "@activities/pharmacy/variants/pos";
import type { CartItem, Till } from "../../hooks/useTill";
import { leftText } from "./left";
import { listedPrice, priceChanged, stepQty } from "../../lib";
import { Amount } from "../Amount";
import { DiscountControl, WHOLE_SALE } from "../DiscountControl";
import { PriceField } from "../PriceField";
import { QuantityField } from "../QuantityField";
import { TILL_WORDS } from "../../tillStrings";

/** `--off`: on a narrow screen the discounts take their width only once there is one, and the names have it until then. */
const COLUMNS = "grid grid-cols-[minmax(0,1fr)_76px_128px_var(--off)_92px_36px] items-center border-b border-line max-xl:ps-3 xl:grid-cols-[48px_minmax(0,1fr)_92px_152px_132px_112px_44px]";
const step = "grid size-9 place-items-center rounded-lg border border-line bg-card text-primary hover:border-primary pointer-coarse:size-11";

/** The sale as an invoice: the newest line on top, beside the scan box it came from. */
export function InvoiceRows({ till }: { till: Till }) {
  const { t } = useErpText(TILL_WORDS);
  const { cart, selectedId } = till;
  const selected = cart.some((x) => x.product.id === selectedId) ? selectedId : cart.at(-1)?.product.id;
  return (
    <div className={`flex min-h-0 flex-1 flex-col ${cart.some((x) => x.discount) ? "[--off:104px]" : "[--off:64px] has-data-[discount-open]:[--off:104px]"}`}>
    <div className={`${COLUMNS} min-h-9 flex-none text-[13px] text-muted-foreground`} aria-hidden>
      <span className="max-xl:hidden" /><span>{t("الصنف")}</span><span className="pr-2 text-right">{t("السعر")}</span><span className="text-center">{t("الكمية")}</span>
      <span className="pr-2 text-right">{t("الخصم")}</span><span className="pr-2 text-right">{t("الإجمالي")}</span><span />
    </div>
    <ul aria-label={t("الفاتورة")} className="min-h-0 flex-1 overflow-y-auto">
      {cart.map((i, at) => <Row key={i.product.id} till={till} i={i} at={at} on={i.product.id === selected} />).reverse()}
    </ul>
    </div>
  );
}

function Row({ till, i, at, on }: { till: Till; i: CartItem; at: number; on: boolean }) {
  const words = useErpText(TILL_WORDS), { t, tf } = words;
  const { setCart, setQty, setSelectedId, barcodeRef, mode, override, pricing, setPricing, discounts, maxDiscount, sums, inFractions, unitPrice, editDiscount } = till;
  const p = i.product, { amount, off } = sums.lines[at];
  const left = p.current_qty == null ? null : D(p.current_qty);
  const over = !!left && D(i.qty).gt(left);
  const back = () => barcodeRef.current?.focus();
  const row = useRef<HTMLLIElement>(null);
  useEffect(() => { if (on) row.current?.scrollIntoView({ block: "nearest" }); }, [on]);
  const price = unitPrice(i);
  const put = (x: Partial<CartItem>) => setCart((c) => c.map((y) => (y.product.id === p.id ? { ...y, ...x } : y)));

  return (
    <li ref={row} aria-current={on ? "true" : undefined} onClick={() => setSelectedId(p.id)}
      className={`group/row ${COLUMNS} min-h-13 ${over ? "bg-destructive/8" : on ? "bg-primary/8" : ""}`}>
      <span className={`num text-center text-[13px] max-xl:hidden ${on ? "font-bold text-primary" : "text-muted-foreground"}`}>{at + 1}</span>
      <span className="min-w-0 py-2 leading-snug">
        <b className="block font-semibold break-words"><bdi>{p.name}</bdi></b>
        {till.pharmacy && <DrugInfo product={p} compact />}
        {over ? (
          <small className="flex flex-wrap items-center gap-x-2 text-[13px] font-semibold text-destructive-ink">
            {leftText(p, words, "line")}
            {left.gt(0) && <button type="button" className="text-primary hover:underline pointer-coarse:min-h-11" onClick={() => setQty(p, left.toString())}>{tf("خليها {n}", { n: fq(left) })}</button>}
          </small>
        ) : till.pharmacy && <UndatedNote product={p} qty={i.qty} />}
        {!over && priceChanged(i, mode, override) && <small className="block text-[13px] text-muted-foreground">{tf(p.price_from ? "بتبدأ من {price}" : "سعر معدّل، الأصلي {price}", { price: money(listedPrice(p, mode)) })}</small>}
      </span>

      <span className="pr-2 text-right text-[15px]">
        {!override && !p.price_from ? <span className="num">{money(price)}</span> : pricing === p.id ? (
          <PriceField name={p.name} value={price.toString()} onPrice={(v) => put({ price: v })} onClose={() => { setPricing(null); back(); }}
            className="h-10 w-full rounded-lg border-2 bg-card text-center font-bold outline-none" />
        ) : <button type="button" aria-label={tf("سعر {name}", { name: p.name })} onClick={(e) => { e.stopPropagation(); setSelectedId(p.id); if (p.price_from) till.askPrice(i); else setPricing(p.id); }}
          className="num -mr-1.5 min-h-9 rounded-lg px-1.5 hover:bg-secondary pointer-coarse:min-h-11">{money(price)}</button>}
      </span>

      <span className="flex items-center justify-center gap-1" onClick={(e) => { e.stopPropagation(); setSelectedId(p.id); }}>
        {on && <button type="button" className={`${step} group-has-data-[discount-open]/row:hidden`} aria-label={t("نقّص")} onClick={() => setQty(p, stepQty(i.qty, -1))}><Minus className="size-4.5" aria-hidden /></button>}
        <QuantityField id={p.id} name={p.name} unit={p.unit} value={i.qty} fractions={inFractions(p)} onSet={(q) => setQty(p, q)} onDone={back}
          className="num h-9 w-12 rounded-lg border border-transparent bg-transparent text-center text-base font-bold hover:bg-secondary focus:border-2 focus:border-primary focus:bg-card focus:outline-none aria-invalid:border-2 aria-invalid:border-destructive xl:w-14 pointer-coarse:h-11" />
        {on && <button type="button" className={`${step} group-has-data-[discount-open]/row:hidden`} aria-label={t("زوّد")} onClick={() => setQty(p, stepQty(i.qty, 1))}><Plus className="size-4.5" aria-hidden /></button>}
      </span>

      <span className="flex pr-0.5 ltr:justify-end rtl:justify-start rtl:has-data-[discount-open]:justify-end">
        {(discounts || i.discount) && <DiscountControl what={p.id} name={p.name} of={amount} value={i.discount} max={maxDiscount} onSet={(discount) => put({ discount })} onDone={back}
          onWhole={() => editDiscount(WHOLE_SALE)}
          className="flex min-h-9 min-w-11 flex-col justify-center ltr:items-end rtl:items-start rounded-lg px-1.5 leading-tight hover:bg-secondary pointer-coarse:min-h-11"
          face={(taken) => taken.gt(0)
            ? <><span className="num font-semibold text-success-ink">{signedMoney("−", taken)}</span>{i.discount?.kind === "percent" && <small className="num text-[13px] text-muted-foreground">{i.discount.value}%</small>}</>
            : on && <span className="text-[13px] font-semibold text-primary">{t("ضيف")}</span>} />}
      </span>
      <span className="pr-2 text-right"><Amount v={amount.minus(off)} className="text-base" /></span>
      <button type="button" aria-label={tf("شيل {name}", { name: p.name })} onClick={(e) => { e.stopPropagation(); sound.click(); setCart((c) => c.filter((x) => x.product.id !== p.id)); }}
        className="grid h-11 place-items-center text-muted-foreground/70 hover:text-destructive-ink"><X className="size-4.5" aria-hidden /></button>
    </li>
  );
}
