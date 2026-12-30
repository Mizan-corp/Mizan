import type Decimal from "decimal.js";
import { useQuery } from "@tanstack/react-query";
import { Banknote, CircleAlert, Landmark, NotebookPen, ReceiptText, Smartphone, Split, User } from "lucide-react";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";

import { Button, ErrorBox, Spinner } from "@/components/ui";
import { Kbd } from "@/components/kit/kbd";
import { D, money, moneyEGP } from "@/lib/format";
import { useHasKeys } from "@/lib/keyboard";
import { type Account, ofBranch } from "@app/components/accounts";
import { AddAccount } from "@app/components/AddAccount";
import { REMEMBERED, remembered } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import { useCurrentShift, useDiscountLimit, usePosSettings } from "../api";
import { whyNot } from "../answerLost";
import { bankOf, CHEQUE_IN, useBanks } from "../banks";
import { type Discount, discountOf, gapDiscount, overLimit, paymentGate } from "../lib";
import { amountsOf, asNotes, bankRow, CASH, type Choice, notesFor, overAccount, type Part, paying, walletRow } from "../paying";
import { Amount } from "./Amount";
import { type Buyer, BuyerDetails } from "./BuyerDetails";
import { AmountBox } from "./AmountBox";
import { isNumberBox, Keypad } from "./Keypad";
import { Name } from "./Name";
import { TillSheet } from "./till/TillSheet";
import { CustomerPick, Standing } from "./CustomerPick";
import { type PayCustomer, useCustomers } from "../customers";
import { PAY_WORDS } from "../payStrings";

/** What is being paid for, whoever made it: the till's cart, a table, a visit. Amounts as the server sends them. */
export interface PayBill {
  /** This bill's key: the same on a second tap and on a retry, so the sale is made once. */
  key: string;
  title?: string;
  /** Whose drawer the cash goes in, and nothing else: the goods may leave from another store. */
  warehouseId: string;
  customer?: PayCustomer | null;
  /** The whole bill: after discounts, with VAT and extras. */
  total: string;
  lines: { id: string; name: string; under?: string; qty: string; amount: string; off: string }[];
  /** Service, delivery: a line each, above the total. */
  extras?: { name: string; amount: string }[];
  /** Both or neither. Without them a gap can't be made a discount. A bill on the server may take a moment, or refuse by
   * throwing; the new total comes in the bill. */
  discount?: Discount | null;
  setDiscount?: (discount: Discount | null) => void | Promise<void>;
  /** The last share of a split bill: what the whole invoice comes to. The buyer is asked for by it, not by `total`. */
  invoiceTotal?: string;
}

/** How it was paid. The parts and `onAccount` add up to the total, less `rounding`. */
export interface Payment {
  parts: Part[];
  onAccount: string;
  /** Piastres let go, under a pound: the server works out the same. */
  rounding: string;
  customerId: string | null;
  /** Who bought it, when the tax authority asks and it was given. For the sale only: it is written nowhere else. */
  buyer?: Buyer;
}

export type Saved =
  /** `already`: this key had made this sale before, with other figures than the ones just confirmed. */
  | { id: string; number: string; already?: boolean }
  /** Money held before the bill (`held`): it has no invoice yet. */
  | { taken: true; id: string }
  /** Kept on this device, to be sent later. The till only, for now. */
  | { waiting: true };

const WAYS = [["cash", "كاش", Banknote], ["wallet", "محفظة", Smartphone], ["bank", "بنك", Landmark], ["credit", "آجل", NotebookPen]] as const;
const link = "inline-flex min-h-11 items-center gap-1.5 font-semibold text-primary hover:underline";
const pick = (on: boolean) => `rounded-xl border bg-card font-semibold hover:border-primary ${on ? "border-primary bg-primary/8 text-primary ring-1 ring-primary" : "border-line"}`;

/** Taking the money for a bill. It never reads the till's cart: the caller passes the bill, makes the sale in
 * `save`, and says what follows. The rules are paying.ts's. */
export function PaymentPanel({ bill, save, onSaved, children, blocked = false, stop, above, onCustomer, headed = false, columns = false, beside = false, hotkeys = true, ready, waiting = false, start, onChoice, held = false }: {
  bill: PayBill;
  /** If it throws, its message is shown and what was typed stays. */
  save: (payment: Payment) => Promise<Saved>;
  onSaved: (saved: Saved, payment: Payment) => void;
  /** The activity's own fields, above the confirm button; `blocked` while one is missing. */
  children?: ReactNode;
  blocked?: boolean;
  /** Why the bill can't be charged as it is: said over the button, which waits until there is no reason. */
  stop?: string | null;
  /** Lines between the customer and the total: the till's discount on the sale. A discount given there on a bill that has
   * `setDiscount` goes through `give`: what was chosen stays, and the new total isn't asked about. */
  above?: ReactNode | ((give: (discount: Discount | null) => Promise<void>) => ReactNode);
  onCustomer?: (id: string | null) => void;
  /** The total is written over the panel: in the title of the sheet it is in. */
  headed?: boolean;
  /** For a wide and short place: what is typed and its keypad on one side, the rest on the other. */
  columns?: boolean;
  /** Beside the cart it charges: a new total is something the cashier has just done, and isn't asked about. */
  beside?: boolean;
  /** F2 and F3. Off while something stands in front of the panel. */
  hotkeys?: boolean;
  /** Confirms once nothing is on its way into the bill (a scan being looked up); `waiting` until then. */
  ready?: (confirm: () => void) => void;
  waiting?: boolean;
  /** What was chosen and typed for this bill before the panel was closed: it opens on it. `onChoice` hears each one. */
  start?: Choice | null;
  onChoice?: (choice: Choice) => void;
  /** Money taken before there is a bill (sales/services/held.py): a table's share, a deposit. In cash, by wallet or bank, to
   * the piastre; never on account, and nobody is asked for. */
  held?: boolean;
}) {
  const { t, tf } = useErpText(PAY_WORDS);
  const keys = useHasKeys();
  const listed = useQuery({ queryKey: ["pos-wallets"], queryFn: () => remembered<Account[]>("/wallets"), ...REMEMBERED }).data;
  const wallets = useMemo(() => ofBranch(listed, bill.warehouseId), [listed, bill.warehouseId]);
  const banks = useBanks(bill.warehouseId);
  const shift = useCurrentShift(bill.warehouseId);
  const maxDiscount = useDiscountLimit();
  const { requireActiveShift, buyerDetailsFrom } = usePosSettings();

  const [choice, setChoice] = useState<Choice>(start ?? CASH);
  const [customerId, setCustomerId] = useState(bill.customer?.id ?? null);
  const customers = useCustomers(true, [customerId]);
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState<"save" | "discount" | null>(null);
  const [error, setError] = useState("");
  const [seen, setSeen] = useState(bill.total);
  const [own, setOwn] = useState(false); // the next new total is this panel's own discount: not news
  const [asking, setAsking] = useState(false);
  const [buyer, setBuyer] = useState<{ name: string | null; id: string }>({ name: null, id: "" }); // no name typed: the customer's
  const [gapTaken, setGapTaken] = useState<{ was: Discount | null; gap: string } | null>(null);

  const total = D(bill.total);
  const customer = customers.data?.find((c) => c.id === customerId) ?? (bill.customer?.id === customerId ? bill.customer : null);
  // Not known isn't closed: it says so, and only cash waits.
  const gate = paymentGate(shift.isPending ? undefined : !!shift.data, requireActiveShift && !shift.isError);
  const { cashAllowed } = gate;
  const bankId = bankOf(banks, choice.bankId), bank = banks?.find((b) => b.id === bankId);
  const p = paying({ ...choice, bankId }, total, { customer, cashAllowed, unlisted: !banks, exact: held });
  const over = overAccount(customer, p.onAccount);
  // The bill grew or shrank from elsewhere: an empty box means «the exact amount», and that has just changed.
  const moved = !beside && !own && !D(seen).eq(total);
  const noShift = !shift.isPending && !cashAllowed;

  // Cash can't be taken without a shift: start with what can be, until a way is chosen.
  const chosen = useRef(!!start);
  useEffect(() => { if (!chosen.current) setChoice((c) => (c.received ? c : { ...c, way: noShift ? "wallet" : "cash" })); }, [noShift]);
  // The caller's customer: a cart brought back after a reload comes with one.
  const theirs = bill.customer?.id ?? null, first = useRef(true);
  useEffect(() => { if (first.current) first.current = false; else setCustomerId(theirs); }, [theirs]);
  // One wallet needs no choosing.
  const only = wallets.length === 1 ? wallets[0].id : "";
  useEffect(() => { if (only) setChoice((c) => (c.walletId ? c : { ...c, walletId: only })); }, [only]);

  const change = (c: Partial<Choice>) => { chosen.current = true; setError(""); setChoice((was) => ({ ...was, ...c })); onChoice?.({ ...choice, ...c }); };
  const choose = (way: Choice["way"]) => {
    change({ ...CASH, walletId: choice.walletId, bankId: choice.bankId, way });
    if (way === "credit" && !customer) setPicking(true);
  };
  const inSplit = amountsOf(choice, total);
  const typeSplit = (row: string, amount: string) => {
    if (amount !== (inSplit[row] ?? "")) change({ split: { ...choice.split, [row]: amount }, fills: row === choice.fills ? "" : choice.fills });
  };
  /** A row takes what the others leave, and less once one of them is typed. */
  const takeRest = (row: string) => {
    const others = Object.entries(choice.split).reduce((s, [k, v]) => (k === row ? s : s.plus(v || "0")), D(0));
    if (others.lt(total)) change({ split: { ...choice.split, [row]: "" }, fills: row });
  };

  // The gap as a discount on the whole bill, if his role may give it.
  const lines = bill.lines.map((l) => ({ name: l.name, amount: D(l.amount), off: D(l.off) }));
  const goods = lines.reduce((s, l) => s.plus(l.amount).minus(l.off), D(0)), whole = discountOf(bill.discount, goods);
  const gap = bill.setDiscount && p.short.gt(0) && p.short.lt(total) && D(maxDiscount).gt(0) ? gapDiscount(p.short, whole, goods.minus(whole), total) : null;
  const gapOver = !!gap && !!overLimit(lines, D(gap.value), maxDiscount);
  const discountTo = async (to: Discount | null, taken: typeof gapTaken) => {
    setBusy("discount"); setError(""); setOwn(true);
    try { await bill.setDiscount!(to); setGapTaken(taken); } catch (e) { setOwn(false); setError((e as Error).message); } finally { setBusy(null); }
  };
  /** The amounts typed for the last total fitted it when a discount was given above them. */
  const fitted = useRef(false);
  const unfit = p.short.gt(0) || p.extra.gt(0) || p.waits === "covered";
  const give = (to: Discount | null) => { fitted.current = !unfit; return discountTo(to, null); };
  useEffect(() => {
    if (!own) return;
    setSeen(bill.total); setOwn(false);
    if (fitted.current && unfit) change({ received: "", split: {}, fills: "" });
    fitted.current = false;
  }, [bill.total]);
  const top = typeof above === "function" ? above(give) : above;

  const off = blocked || !!stop || !bill.lines.length || !!busy || moved || !gate.canPay || (!!p.waits && p.waits !== "customer");
  const label = p.waits === "customer" ? t("اختار العميل") : blocked ? t("كمّل البيانات الأول") : choice.way === "credit" ? t("سجّل على الحساب")
    : choice.way === "wallet" || choice.way === "bank" ? t("التحويل وصل") : t("تم الدفع");
  // Asked last, once the money is settled, and only while the total is what they ask it from.
  const invoice = D(bill.invoiceTotal ?? bill.total);
  const asks = !held && !!buyerDetailsFrom && invoice.gte(buyerDetailsFrom), buyerShown = asking && asks && !moved && !picking;
  const confirm = async (given?: Buyer | "later") => {
    if (off) return;
    if (p.waits === "customer") return setPicking(true);
    if (asks && !given) return setAsking(true);
    const payment: Payment = { parts: p.parts, onAccount: p.onAccount.toFixed(2), rounding: p.rounding.toFixed(2), customerId };
    if (asks && given && given !== "later") payment.buyer = given;
    setBusy("save"); setError("");
    try { const saved = await save(payment); setBuyer({ name: null, id: "" }); onSaved(saved, payment); } catch (e) { setError(whyNot(e, label, { tf })); } finally { setAsking(false); setBusy(null); }
  };

  // Run later, it confirms the bill as it is by then.
  const latest = useRef(confirm);
  useEffect(() => { latest.current = confirm; });
  const press = (given?: Buyer | "later") => { if (ready) ready(() => void latest.current(given)); else void confirm(given); };

  const pressed = useRef<Record<string, () => unknown>>({});
  useEffect(() => { pressed.current = !hotkeys ? {} : buyerShown ? { F2: () => document.querySelector<HTMLFormElement>("#pay-buyer form")?.requestSubmit() } : { F2: () => press(), F3: () => { if (!busy && !held) choose("credit"); } }; });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "F2" || e.key === "F3") { e.preventDefault(); void pressed.current[e.key]?.(); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // On a touch screen the keypad comes with the box being typed in, always in the same place: over the button. It
  // stays when another button is pressed: going then would move that button from under the finger.
  const [typing, setTyping] = useState(false);
  const box = useRef<HTMLInputElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => { setTyping(false); if (scroller.current) scroller.current.scrollTop = 0; }, [choice.way]);
  // The keypad beside the boxes types into the first until one is pressed.
  const typed = useRef<HTMLDivElement>(null);
  useEffect(() => { if (columns) box.current = typed.current?.querySelector("[data-cart-number]") ?? null; }, [columns, choice.way]);
  useEffect(() => { if (typing && !keys && scroller.current?.contains(document.activeElement)) document.activeElement!.scrollIntoView({ block: "center" }); }, [typing, keys]);
  // The change comes over the keypad once there is some, and takes its room from the box being typed in: that stays whole.
  useEffect(() => { if (typing && !keys && scroller.current?.contains(document.activeElement)) document.activeElement!.scrollIntoView({ block: "nearest" }); }, [choice, typing, keys]);

  const pickCustomer = <CustomerPick customers={customers.data} failed={customers.error?.message} onRetry={() => customers.refetch()} picked={customerId} onBack={columns ? undefined : () => setPicking(false)}
      onPick={(c) => { setError(""); setCustomerId(c?.id ?? null); setPicking(false); onCustomer?.(c?.id ?? null); }} />;
  if (picking && !columns) return pickCustomer;
  const buyerStep = buyerShown && (
    <div id="pay-buyer" className="contents">
      <BuyerDetails from={buyerDetailsFrom!} total={invoice} name={buyer.name ?? customer?.name.slice(0, 100) ?? ""} id={buyer.id} busy={!!busy || waiting}
        onName={(name) => setBuyer((b) => ({ ...b, name }))} onId={(id) => setBuyer((b) => ({ ...b, id }))} onBack={columns ? undefined : () => setAsking(false)} onCharge={(b) => press(b ?? "later")} />
    </div>
  );
  if (buyerStep && !columns) return buyerStep;

  const split = choice.way === "split";
  const splitting = <button type="button" className={`${link} shrink-0 whitespace-nowrap`} onClick={() => choose(split ? (cashAllowed ? "cash" : "wallet") : "split")}><Split className="size-4" aria-hidden />{split ? t("ادفع بطريقة واحدة") : t("قسّم الدفع")}</button>;
  const rows: [string, string, typeof Banknote][] = [
    ...(cashAllowed ? [["cash", t("كاش"), Banknote] as [string, string, typeof Banknote]] : []),
    ...wallets.map((w): [string, string, typeof Banknote] => [walletRow(w.id), w.name, Smartphone]),
    ...(banks ?? []).map((b): [string, string, typeof Banknote] => [bankRow(b.id), b.name, Landmark]),
    // Not known here yet: the server finds the account. What was typed before it was known stays in sight.
    ...(!banks || inSplit.bank ? [["bank", t("بنك"), Landmark] as [string, string, typeof Banknote]] : []),
    ...(!held && (!banks || banks.length || inSplit.cheque) ? [["cheque", t("شيك"), ReceiptText] as [string, string, typeof Banknote]] : []),
  ];
  const pickBank = (label: string) => (
    <div role="radiogroup" aria-label={label} className="grid grid-cols-2 gap-2">
      {banks!.map((b) => <button key={b.id} type="button" role="radio" aria-checked={bankId === b.id} onClick={() => change({ bankId: b.id })} className={`min-h-13 px-2 py-1.5 ${pick(bankId === b.id)}`}>{b.name}</button>)}
    </div>
  );
  const cashBox = (
    <label className={columns ? "flex flex-col gap-1.5" : "flex items-center justify-between gap-3"}>
      <span className="font-semibold">{t("استلمت")}</span>
      <AmountBox id="pay-received" value={choice.received} onType={(received) => change({ received })} placeholder={money(total)}
        className={`num h-14 scroll-my-2 rounded-xl text-2xl font-bold ${columns ? "w-full text-center" : "w-44 text-end"}`} />
    </label>
  );
  const splitRows = (
    <div className="flex flex-col gap-2">
      {rows.map(([row, name, Icon]) => {
        const on = D(inSplit[row] || "0").gt(0);
        return (
          <div key={row} className="grid grid-cols-[1fr_9.5rem] gap-2">
            <button type="button" onClick={() => takeRest(row)} className={`flex min-h-12 min-w-0 items-center gap-2.5 px-3 py-1.5 text-start ${pick(on)}`}><Icon className="size-5 shrink-0" aria-hidden /><Name>{name}</Name></button>
            <AmountBox aria-label={name} placeholder="0" value={inSplit[row] ?? ""} onType={(v) => typeSplit(row, v)}
              className={`num h-12 scroll-my-2 rounded-xl text-end text-lg font-bold ${on ? "border-primary" : ""}`} />
          </div>
        );
      })}
    </div>
  );
  const cheque = D(inSplit.cheque || "0").gt(0) && !!banks?.length && (<>
    {banks.length > 1 && <><span className="font-semibold">{t("الشيك على حساب إيه؟")}</span>{pickBank(t("الشيك على حساب إيه؟"))}</>}
    {bank && <p className="text-sm text-muted-foreground">{tf(CHEQUE_IN, { name: bank.name })}</p>}
  </>);
  const splitRest = (<>
    {cheque}
    {banks?.length === 0 && <AddAccount folded kind="bank" branch={bill.warehouseId} />}
    {!held && <button type="button" aria-pressed={choice.rest} onClick={() => { change({ rest: !choice.rest }); if (!choice.rest && !customer) setPicking(true); }}
      className={`flex min-h-12 items-center gap-2.5 px-3 ${pick(choice.rest)}`}><NotebookPen className="size-5" aria-hidden /><span className="flex-1 text-start">{t("سجّل الباقي آجل")}</span>{choice.rest && <Amount v={p.onAccount} />}</button>}
    <p className="text-sm text-muted-foreground">{t("دوس على اسم الطريقة تاخد الباقي كله.")}</p>
  </>);
  const account = customer && p.onAccount.gt(0) && <Account customer={customer} bill={p.onAccount} over={over} />;
  // All of it on his account: nothing to type, so what he will owe takes the keypad's place.
  const amounts = choice.way === "cash" || split, accountApart = columns && !amounts;
  const onKeypad = typing && !keys && !columns;
  // What is left, or goes back: over the keypad while it is typed, in sight.
  const status = (
    <div aria-live="polite">
      {p.waits === "covered" ? <p className="font-semibold text-destructive-ink">{t("اللي دخل يغطي الفاتورة كلها، فمفيش باقي للآجل.")}</p>
        : p.short.gt(0) ? <Line name={t("لسه ناقص")} v={p.short} tone="text-destructive-ink" />
          : p.extra.gt(0) ? <Line name={t("زيادة عن المطلوب")} v={p.extra} tone="text-destructive-ink" />
            : p.change.gt(0) ? <><Line name={t("الباقي للعميل")} v={p.change} tone="text-success-ink" /><p className="text-end text-sm text-muted-foreground"><span className="num">{asNotes(p.change)}</span></p></>
              : p.rounding.gt(0) ? <p className="text-sm text-muted-foreground">{tf("الفرق {gap} خصم تقريب", { gap: moneyEGP(p.rounding) })}</p>
                : split && !choice.rest && <p className="font-semibold text-success-ink">{t("كده المبلغ كامل")}</p>}
    </div>
  );

  const panel = (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-inherit text-base" onFocus={(e) => { if (isNumberBox(e.target) && !e.target.closest("[data-discount-open]")) { box.current = e.target; setTyping(true); } else if (e.target instanceof HTMLInputElement) setTyping(false); }}>
     <div ref={scroller} className="-mx-1 flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto bg-inherit px-1 pb-2">
      {bill.title && <h3 className="text-lg font-bold">{bill.title}</h3>}
      {headed && !columns ? (
        <div className="flex items-center justify-between gap-4">
          {held ? <span /> : <button type="button" onClick={() => setPicking(true)} className={`${link} min-w-0 text-start`}><User className="size-4.5 shrink-0" aria-hidden />{customer ? <Name>{customer.name}</Name> : t("عميل نقدي")}
            {customer && p.onAccount.isZero() && !D(customer.balance).isZero() && <Standing balance={customer.balance} say={{ t, tf }} />}</button>}
          {splitting}
        </div>
      ) : !held && (      <button type="button" onClick={() => setPicking(true)} className="group flex min-h-12 w-full items-center gap-3 border-b border-line pb-2 text-start">
        <User className="size-5 shrink-0" aria-hidden />
        <span className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-3">
          <b className="min-w-0 font-semibold">{customer ? <Name>{customer.name}</Name> : t("عميل نقدي")}</b>
          {customer && p.onAccount.isZero() && <Standing balance={customer.balance} say={{ t, tf }} />}
        </span>
        <span className="shrink-0 font-semibold text-primary group-hover:underline">{customer ? t("غيّر") : t("اختار")}</span>
      </button>
      )}

      {columns ? <div className="flex items-center justify-between gap-3">{top}{splitting}</div> : top}
      <div className="empty:hidden">
        {bill.extras?.map((x) => <p key={x.name} className="flex justify-between text-sm text-muted-foreground"><span>{x.name}</span><span className="num">{money(x.amount)}</span></p>)}
        {!headed && <p className="flex items-baseline justify-between gap-3"><span className="text-lg font-semibold">{t("المطلوب")}</span><Amount v={total} className="text-5xl leading-tight" /></p>}
        {gapTaken && (
          <p className="text-sm text-muted-foreground">{tf("نزّلنا الفرق {gap} من الفاتورة.", { gap: moneyEGP(gapTaken.gap) })}{" "}
            <button type="button" className={link} disabled={!!busy} onClick={() => discountTo(gapTaken.was, null)}>{t("رجّعه")}</button></p>
        )}
        {moved && (
          <p role="alert" className="mt-1 flex items-center justify-between gap-3 rounded-xl bg-warning/15 px-3 py-1 font-semibold">
            <span>{tf("المطلوب كان {was} وبقى {now}.", { was: moneyEGP(seen), now: moneyEGP(total) })}</span>
            <button type="button" className={`${link} min-w-11 justify-center`} onClick={() => setSeen(bill.total)}>{t("تمام")}</button>
          </p>
        )}
      </div>

      {!headed && <div className="flex items-center justify-between gap-3">
        <span className="font-semibold">{t("هيدفع إزاي؟")}</span>
        {splitting}
      </div>}

      {!split && (
        <div role="radiogroup" aria-label={t("طريقة الدفع")} className={`grid ${held ? "grid-cols-3" : "grid-cols-4"} gap-2`}>
          {WAYS.filter(([way]) => !held || way !== "credit").map(([way, name, Icon]) => (
            <button key={way} type="button" role="radio" aria-checked={choice.way === way} disabled={way === "cash" && noShift} onClick={() => choose(way)}
              className={`flex min-h-[clamp(3rem,8.5svh,4rem)] flex-col items-center justify-center gap-0.5 disabled:opacity-45 ${pick(choice.way === way)}`}><Icon className="size-5.5" aria-hidden />{t(name)}</button>
          ))}
        </div>
      )}
      {shift.isError ? <ErrorBox message={t("مقدرناش نتأكد إن الوردية مفتوحة، فالكاش مستني.")} onRetry={() => shift.refetch()} />
        : noShift && <p role="status" className="text-sm text-warning-ink">{t(gate.canPay ? "الكاش محتاج وردية مفتوحة. اختار طريقة تانية أو افتح وردية." : "الوردية مقفولة. افتحها الأول عشان تبيع.")}</p>}

      {choice.way === "cash" && (<>
        {!columns && cashBox}
        {/* On the keypad the amount is typed, and there is no room to show these whole. */}
        {total.gt(0) && !onKeypad && <div className="grid auto-cols-fr grid-flow-col gap-2">
          <button type="button" aria-pressed={!choice.received} onClick={() => change({ received: "" })} className={`min-h-12 ${pick(!choice.received)}`}>{t("بالظبط")}</button>
          {notesFor(total).map((v) => (
            <button key={v} type="button" aria-pressed={D(choice.received || "0").eq(v)} onClick={() => change({ received: String(v) })} className={`num min-h-12 ${pick(D(choice.received || "0").eq(v))}`}>{v.toLocaleString("en-US")}</button>
          ))}
        </div>}
      </>)}

      {choice.way === "wallet" && (wallets.length ? (<>
        {!only && <div role="radiogroup" aria-label={t("اختار المحفظة")} className="grid grid-cols-2 gap-2">
          {wallets.map((w) => <button key={w.id} type="button" role="radio" aria-checked={choice.walletId === w.id} onClick={() => change({ walletId: w.id })} className={`min-h-13 px-2 py-1.5 ${pick(choice.walletId === w.id)}`}>{w.name}</button>)}
        </div>}
        <p className="text-sm text-muted-foreground">{t("استنى رسالة التحويل قبل ما تأكد.")}</p>
      </>) : listed && <AddAccount kind="wallet" branch={bill.warehouseId} />)}
      {choice.way === "bank" && (banks?.length === 0 ? <AddAccount kind="bank" branch={bill.warehouseId} /> : (<>
        {banks && banks.length > 1 && <><span className="font-semibold">{t("اختار الحساب البنكي")}</span>{pickBank(t("اختار الحساب البنكي"))}</>}
        {(bank || !banks) && <p className="text-sm text-muted-foreground">{bank ? tf("هتدخل «{name}»، مش الدرج.", { name: bank.name }) : t("الفلوس تدخل حساب البنك، مش الدرج.")}</p>}
      </>))}

      {split && <div className="flex flex-col gap-2">{!columns && splitRows}{splitRest}</div>}

      {!onKeypad && <div className="sticky -bottom-2 z-10 -mb-2 bg-inherit pb-2">{status}</div>}
      {!held && p.short.gt(0) && p.short.lt(total) && (
        <div className="grid grid-cols-2 gap-2">
          <Button variant="outline" className="h-12" onClick={() => { change({ way: "split", split: split ? choice.split : { cash: choice.received }, rest: true }); if (!customer) setPicking(true); }}>{t("سجّل الباقي آجل")}</Button>
          {gap && <Button variant="outline" className="h-12" disabled={gapOver || !!busy} onClick={() => discountTo(gap, { was: bill.discount ?? null, gap: p.short.toFixed(2) })}>{t("اعمل الفرق خصم")}</Button>}
          {gapOver && <p className="col-span-2 text-sm text-muted-foreground">{tf("الخصم ده أكبر من المسموح لك ({max}%)", { max: maxDiscount })}</p>}
        </div>
      )}

      {!accountApart && account}
      {children}

     </div>
      <div className="sticky bottom-0 flex-none space-y-2.5 bg-inherit pt-2">
        {onKeypad && <>{status}<Keypad to={box} /></>}
        {columns && <p className="flex items-baseline justify-between gap-3"><span className="text-lg font-semibold">{t("المطلوب")}</span><Amount v={total} className="text-4xl" /></p>}
        {stop && <p role="status" className="font-semibold text-destructive-ink">{stop}</p>}
        {error && !stop && <ErrorBox message={error} />}
        <button type="button" disabled={off} onClick={() => press()}
          className={`flex min-h-[clamp(3.5rem,9.5svh,4.5rem)] w-full items-center gap-3 rounded-xl ${columns ? "justify-center" : ""} bg-primary px-5 text-lg font-bold text-primary-foreground hover:bg-primary-hover disabled:bg-muted disabled:text-muted-foreground`}>
          {busy === "save" || waiting ? <span className="mx-auto"><Spinner /></span> : <><span>{label}</span>{!columns && <span className="ms-auto"><Amount v={total} className="text-2xl" /></span>}{keys && <Kbd className="border-current/40 bg-transparent text-current">F2</Kbd>}</>}
        </button>
      </div>
    </div>
  );
  if (!columns) return panel;
  return (
    <div ref={typed} className="grid min-h-0 flex-1 grid-cols-2 gap-5 bg-inherit">
      <div className="flex min-h-0 flex-col gap-3" onFocus={(e) => { if (isNumberBox(e.target)) box.current = e.target; }}>
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-1"><div className="mt-auto">{split ? splitRows : choice.way === "cash" ? cashBox : account}</div></div>
        {(amounts || !account) && <Keypad to={box} off={!amounts} />}
      </div>
      {panel}
      <TillSheet open={picking} onClose={() => setPicking(false)} title={t("اختار العميل")}>{pickCustomer}</TillSheet>
      <TillSheet open={!!buyerStep} onClose={() => { if (!busy) setAsking(false); }} title={t("بيانات المشتري")}>{buyerStep}</TillSheet>
    </div>
  );
}

const Line = ({ name, v, tone }: { name: string; v: Decimal; tone: string }) => (
  <p className={`flex items-baseline justify-between gap-3 ${tone}`}><span className="font-semibold">{name}</span><Amount v={v} className="text-2xl" /></p>
);

/** What he owed, this bill, and what he will owe. Money of his on the account pays for it first. */
function Account({ customer, bill, over }: { customer: PayCustomer; bill: Decimal; over: Decimal | null }) {
  const { t, tf } = useErpText();
  const before = D(customer.balance), after = before.plus(bill);
  const row = "flex justify-between gap-3 py-1.5";
  return (
    <div>
      <dl className="text-muted-foreground">
        <div className={row}><dt>{t(before.lt(0) ? "ليه من قبل" : "عليه من قبل")}</dt><dd className="num">{money(before.abs())}</dd></div>
        <div className={row}><dt>{t("الفاتورة دي")}</dt><dd className="num">{money(bill)}</dd></div>
        <div className={`${row} border-t border-line text-lg font-bold ${over ? "text-destructive-ink" : "text-foreground"}`}><dt>{t(after.lt(0) ? "هيفضل ليه" : "هيبقى عليه")}</dt><dd className="num">{money(after.abs())}</dd></div>
        {customer.credit_limit && <div className={row}><dt>{t("حد الآجل")}</dt><dd className="num">{money(customer.credit_limit)}</dd></div>}
      </dl>
      {over && <p role="alert" className="mt-1 flex gap-2 rounded-xl bg-destructive/10 px-3 py-2.5 text-destructive-ink"><CircleAlert className="mt-0.5 size-5 shrink-0" aria-hidden />{tf("كده يعدّي حد الآجل بـ {over}. خد جزء كاش بالتقسيم، أو المدير يرفع الحد.", { over: moneyEGP(over) })}</p>}
    </div>
  );
}
