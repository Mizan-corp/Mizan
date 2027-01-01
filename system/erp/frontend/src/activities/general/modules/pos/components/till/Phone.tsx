import { Ellipsis, Menu, Pause, Percent, Printer, Search, X } from "lucide-react";
import { type CSSProperties, useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui";
import { D, formatTime, money, qty as fq, signedMoney } from "@/lib/format";
import { printReceipt, printSale } from "@app/lib/documents";
import { useErpText } from "@app/lib/erpStrings";
import { unitName } from "@app/lib/unitName";
import { DrugInfo, UndatedNote } from "@activities/pharmacy/variants/pos";
import type { CartItem, Till } from "../../hooks/useTill";
import { priceChanged } from "../../lib";
import { Amount } from "../Amount";
import { WHOLE_SALE } from "../DiscountControl";
import { MissedCodes } from "../MissedCodes";
import { NoBranch } from "../NoBranch";
import { ConnectionNotice, SavedSalesChips } from "../SavedSales";
import { Ended } from "./Ended";
import { EditSheet } from "./EditSheet";
import { leftText } from "./left";
import { Nothing } from "./Nothing";
import { Paying } from "./PaySide";
import { Places } from "./Rail";
import { type Charged, SaleDone } from "./SaleDone";
import { ServicesButton } from "../ServicesPick";
import { Hits, ScanInput, useFinder } from "./ScanBox";
import { TillDialogs } from "./TillDialogs";
import { TillSheet } from "./TillSheet";
import { TILL_WORDS } from "../../tillStrings";

const after = "flex min-h-15 flex-1 items-center justify-center gap-2.5 rounded-xl px-2 text-lg leading-tight font-bold";
const icon = "relative grid size-12 shrink-0 place-items-center rounded-xl active:bg-secondary";

/** What a phone's keyboard leaves of the screen: the page itself doesn't shrink for it. */
function useAboveKeyboard(on: boolean): CSSProperties | undefined {
  const [room, setRoom] = useState<CSSProperties>();
  useEffect(() => {
    const view = window.visualViewport;
    if (!on || !view) return;
    const look = () => setRoom({ position: "fixed", insetInline: 0, top: view.offsetTop, height: view.height });
    look();
    view.addEventListener("resize", look);
    view.addEventListener("scroll", look);
    return () => { view.removeEventListener("resize", look); view.removeEventListener("scroll", look); setRoom(undefined); };
  }, [on]);
  return room;
}

/** What a phone and an upright tablet do alike: finding by touch, opening the payment, and keeping the line last added in sight. */
export function useTouch(till: Till) {
  const { cart, shiftMissing, settings, gate, saleDone, savedSale, payOpen, setPayOpen, setSheet, barcodeRef, keys } = till;
  const finder = useFinder(till);
  const [tapped, setTapped] = useState(false);
  // Digits are a scan until the box itself is pressed.
  const finding = tapped || /\D/.test(till.search.trim());
  const [charged, setCharged] = useState<Charged | null>(null);
  const sold = !cart.length && !!(saleDone || savedSale);
  const closed = shiftMissing && settings.requireActiveShift;

  // What was found is on the sale: back to it, and the device's keyboard goes.
  const stop = () => { setTapped(false); till.setSearch(""); if (!keys) barcodeRef.current?.blur(); };
  const lines = useRef<HTMLUListElement>(null);
  const toLine = () => lines.current?.querySelector("[data-on]")?.scrollIntoView({ block: "nearest" });
  const shown = useRef(cart);
  useEffect(() => { if (!finding) toLine(); }, [finding]);
  useEffect(() => {
    if (shown.current === cart) return;
    shown.current = cart;
    if (finding) stop();
    else toLine();
  });
  // A shift opened with nothing to charge: there is nothing to pay.
  useEffect(() => { if (payOpen && !cart.length && !closed) setPayOpen(false); });
  // Turned on its side, a tablet has these beside the sale.
  useEffect(() => () => { setPayOpen(false); setSheet(null); }, []);
  const pay = () => { if (closed || (cart.length && gate.canPay)) till.start({ go: () => { if (closed || till.sellable()) setPayOpen(true); } }); };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "F2" && !till.dialogOpen) { e.preventDefault(); pay(); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  return { finder, finding, setTapped, stop, lines, charged, setCharged, sold, closed, pay };
}
export type Touch = ReturnType<typeof useTouch>;

export function TopBar({ till }: { till: Till }) {
  const { t, tf } = useErpText(TILL_WORDS);
  const { held, setSheet, shift, shiftMissing } = till;
  return (
    <header inert={till.paying} className="flex min-h-16 flex-none items-center gap-1 border-b border-line px-2">
      <button type="button" className={icon} aria-label={t("القايمة")} onClick={() => setSheet("places")}><Menu className="size-6" aria-hidden /></button>
      <div className="min-w-0 flex-1 px-1"><h1 className="text-lg leading-tight font-bold">{t("البيع")}</h1>
        <p className="truncate text-[13px] text-muted-foreground">{till.branchName}{till.mode === "wholesale" && <> · <b className="text-primary">{t("سعر الجملة")}</b></>}{shift.data ? <> · {tf("الوردية من {time}", { time: formatTime(shift.data.started_at) })}</> : shiftMissing && <> · {t("مفيش وردية مفتوحة")}</>}</p></div>
      <SavedSalesChips onOpen={() => till.setQueueOpen(true)} />
      {held.length > 0 && <button type="button" className={icon} aria-label={t("المتعلّقة")} onClick={() => till.setResumeOpen(true)}><Pause className="size-6" aria-hidden />
        <span className="num absolute end-1 top-1 grid h-5 min-w-5 place-items-center rounded-full bg-primary px-1 text-xs font-bold text-primary-foreground">{held.length}</span></button>}
      <button type="button" className={icon} aria-label={t("المزيد")} onClick={() => till.setMoreOpen(true)}><Ellipsis className="size-6" aria-hidden /></button>
    </header>
  );
}

export function TouchSearch({ till, touch }: { till: Till; touch: Touch }) {
  const { t } = useErpText(TILL_WORDS);
  return (
    <div className="flex gap-2.5">
    <label onClick={() => { if (!till.paying) touch.setTapped(true); }} className="flex h-14 min-w-0 flex-1 items-center gap-2.5 rounded-xl border border-line bg-card px-4 text-muted-foreground focus-within:border-primary">
      <Search className="size-5.5 shrink-0" aria-hidden /><ScanInput finder={touch.finder} till={till} up narrow={till.sellsServices} className="h-full text-lg" />
      {!!till.search && <button type="button" aria-label={t("امسح اللي اتكتب")} onClick={() => till.setSearch("")} className="-me-3 grid size-12 place-items-center"><X className="size-5" aria-hidden /></button>}
    </label>
    <ServicesButton till={till} className="h-14 rounded-xl border border-line bg-card px-4 font-semibold active:bg-secondary" />
    </div>
  );
}

/** What opens over the sale on both. */
export function TouchSheets({ till, touch, pay }: { till: Till; touch: Touch; pay: boolean }) {
  const { t } = useErpText(TILL_WORDS);
  const { payOpen, setPayOpen, paying, sheet, setSheet } = till;
  return (<>
    <TillSheet open={pay && payOpen} onClose={() => { if (!paying) setPayOpen(false); }} title={touch.closed ? t("الوردية") : <span className="flex items-baseline gap-2">{t("المطلوب")} <Amount v={till.total} className="text-3xl" /></span>}><Paying till={till} onCharged={touch.setCharged} /></TillSheet>
    <TillSheet open={sheet === "places"} onClose={() => setSheet(null)} title={till.branchName ?? t("القايمة")}><Places /></TillSheet>
    <EditSheet till={till} what={sheet} onClose={() => setSheet(null)} />
    <TillDialogs till={till} phone />
  </>);
}

/** The till in one hand: the sale is the screen, and finding, paying and changing a line are under the thumb. */
export function Phone({ till }: { till: Till }) {
  const { t } = useErpText(TILL_WORDS);
  const { cart, total, sums, saleDiscount, discounts, ended, gate, saleDone, savedSale, printTemporary, paying, setSheet } = till;
  const touch = useTouch(till), { finder, finding, stop, sold, closed, pay } = touch;
  const room = useAboveKeyboard(finding);
  const quotation = saleDone?.status === "quotation";

  return (
    <div style={room} className="z-40 flex h-full min-h-0 flex-col bg-background text-base">
      {finding ? (
        <header className="flex min-h-16 flex-none items-center gap-3 px-4">
          <h1 className="flex-1 text-lg font-bold">{t("ضيف صنف")}</h1>
          <Button variant="outline" className="h-12 text-base" onClick={stop}>{cart.length ? <>{t("ارجع للفاتورة")} <span className="num">({cart.length})</span></> : t("ارجع")}</Button>
        </header>
      ) : (
        <TopBar till={till} />
      )}
      <div className="flex-none px-2 pt-2 empty:hidden"><ConnectionNotice syncedAt={till.kept.data?.at} /></div>

      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto bg-card" inert={paying}>
        {till.noBranch ? <div className="p-4"><NoBranch title="نقطة البيع" /></div>
          : ended ? <div className="p-4"><Ended till={till} /></div>
          : finding ? <Hits finder={finder} till={till} up className="mt-auto" />
            : sold ? <div className="flex flex-1 flex-col p-5"><SaleDone till={till} charged={touch.charged} bare /></div>
              : !cart.length ? <Nothing till={till} />
                : (<>
                  <ul ref={touch.lines} aria-label={t("الفاتورة")}>{cart.map((i, at) => <SaleLine key={i.product.id} till={till} i={i} at={at} onOpen={() => setSheet(i.product.id)} />)}</ul>
                  {(discounts || saleDiscount) && (
                    <button type="button" onClick={() => setSheet(WHOLE_SALE)} className="flex min-h-14 items-center gap-2.5 px-4 font-semibold text-primary">
                      <Percent className="size-5" aria-hidden />{t("خصم على الفاتورة")}
                      {sums.whole.gt(0) && <span className="ms-auto text-success-ink"><span className="num">{signedMoney("−", sums.whole)}{saleDiscount?.kind === "percent" && ` (${saleDiscount.value}%)`}</span></span>}</button>
                  )}
                </>)}
      </main>

      {!ended && !till.noBranch && (
        <footer className="flex-none space-y-2.5 border-t border-line px-3 pt-3 pb-[max(.75rem,env(safe-area-inset-bottom))]">
          <MissedCodes codes={till.missed} onPick={till.answerMissed} onSeen={(code) => till.setMissed((m) => m.filter((x) => x.code !== code))} />
          <TouchSearch till={till} touch={touch} />
          {finding ? null : sold ? (<>
            <div className="flex gap-2.5">
              {saleDone && <button type="button" className={`${after} border border-line bg-card`} onClick={() => void (quotation ? printSale : printReceipt)(saleDone.id)}><Printer className="size-5.5 shrink-0" aria-hidden />{t(quotation ? "اطبع عرض السعر" : "اطبع الإيصال")}</button>}
              {savedSale && printTemporary && <button type="button" className={`${after} border border-line bg-card`} onClick={() => printTemporary(savedSale.id, savedSale.receipt)}><Printer className="size-5.5 shrink-0" aria-hidden />{t("طباعة إيصال مؤقت")}</button>}
              <button type="button" className={`${after} bg-primary text-primary-foreground`} onClick={() => { till.setSaleDone(null); till.setSavedSale(null); }}>{t("بيعة جديدة")}</button>
            </div>
            {!saleDone?.before && <p className="text-center text-sm text-muted-foreground">{t("أو امسح أول صنف للعميل اللي بعده.")}</p>}
          </>) : (
            <button type="button" disabled={!closed && (!cart.length || !gate.canPay)} onClick={pay}
              className="flex min-h-15 w-full items-center gap-3 rounded-xl bg-primary px-5 text-lg font-bold text-primary-foreground disabled:bg-muted disabled:text-muted-foreground">
              {closed ? <span className="mx-auto">{t("افتح الوردية")}</span> : <><span>{t("ادفع")}</span><Amount v={total} className="ms-auto text-2xl" /></>}</button>
          )}
        </footer>
      )}

      <TouchSheets till={till} touch={touch} pay />
    </div>
  );
}

/** `on`: the one the tablet's keypad is for. */
export function SaleLine({ till, i, at, on, onOpen }: { till: Till; i: CartItem; at: number; on?: boolean; onOpen: () => void }) {
  const words = useErpText(TILL_WORDS), { t, tf, en } = words;
  const { sums, unitPrice, mode, override, selectedId } = till;
  const p = i.product, { amount, off } = sums.lines[at], left = p.current_qty == null ? null : D(p.current_qty);
  const over = !!left && D(i.qty).gt(left), lit = on ?? selectedId === p.id;
  return (
    <li data-on={lit || undefined} className={`border-b border-line ${over ? "bg-destructive/8" : lit ? "bg-primary/5" : ""}`}>
      <button type="button" onClick={onOpen} className="flex min-h-18 w-full items-center gap-3 px-4 py-2 text-start active:bg-secondary">
        <span className={`num grid h-12 min-w-12 shrink-0 place-items-center rounded-xl border bg-card ${on ? "border-2 border-primary" : "border-line"} px-1.5 text-lg font-bold`}>{fq(i.qty)}</span>
        <span className="min-w-0 flex-1"><b className="block leading-snug font-semibold"><bdi>{p.name}</bdi></b>{till.pharmacy && <><DrugInfo product={p} compact />{!over && <UndatedNote product={p} qty={i.qty} />}</>}
          <small className="flex flex-wrap gap-x-2 text-sm text-muted-foreground">
            {over ? <span className="font-semibold text-destructive-ink">{leftText(p, words, "line")}</span>
              : (!D(i.qty).eq(1) || off.gt(0) || priceChanged(i, mode, override)) && <span>{tf(p.unit.trim() === "عدد" ? "{price} للواحد" : "{price} لكل {unit}", { price: money(unitPrice(i)), unit: unitName(p.unit, en, 1) })}</span>}
            {off.gt(0) && <span className="font-semibold text-success-ink">{t("خصم")} <span className="num">{i.discount?.kind === "percent" ? `${i.discount.value}%` : money(off)}</span></span>}
          </small></span>
        <Amount v={amount.minus(off)} className="text-lg" />
      </button>
    </li>
  );
}
