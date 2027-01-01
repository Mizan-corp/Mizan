// The point of sale's and the shifts screen's rules, kept apart from the screens so they are
// tested: the workspace's POS settings, a cart line's price (the product's, or another one for
// those allowed), whether a sale can be paid without a shift, and the drawer's rows.
import Decimal from "decimal.js";
import { D, readAmount } from "@/lib/format";
import { countForm } from "@app/lib/countForm";
import { normalUnit, twoReadings } from "@app/lib/quantity";
import { readMoney, UNREAD } from "./money";

export type Can = (perm: string) => boolean;

// ── Settings (settings.json; the server enforces the first two) ───────────────────────────────

export interface PosSettings {
  requireActiveShift: boolean;
  allowPriceOverride: boolean;
  autoPrintReceipt: boolean;
  enableQuickNumpad: boolean;
  /** Units sold in fractions (2.5 metres), normalised; every other unit is sold whole. */
  fractionalUnits: string[];
}

/** Until the settings are read, and settings.json's own default. */
const FRACTIONAL_UNITS = "كيلو، كيلوجرام، كجم، كغ، جرام، جم، طن، متر، م، سم، متر مربع، م2، متر مكعب، م3، لتر، ل، مل، ياردة، قدم، "
  + "kg، g، ton، m، cm، m2، m3، l، ml، meter، metre، liter، litre";

const on = (v: unknown, fallback: boolean): boolean => {
  if (v === undefined || v === null || v === "") return fallback;
  if (typeof v === "string") return ["1", "true", "yes", "on"].includes(v.trim().toLowerCase());
  return Boolean(v);
};

/** The values of GET /pos/settings, with the defaults of settings.json. */
export function posSettings(values?: Record<string, unknown> | null): PosSettings {
  const v = values ?? {};
  return {
    requireActiveShift: on(v.require_active_shift, true),
    allowPriceOverride: on(v.allow_price_override, false),
    autoPrintReceipt: on(v.auto_print_receipt, false),
    enableQuickNumpad: on(v.enable_quick_numpad, true),
    fractionalUnits: String(v.fractional_units ?? FRACTIONAL_UNITS).split(/[،,؛;\n]/).map(normalUnit).filter(Boolean),
  };
}

/** Another price than the product's: the setting is on and the user holds the permission (the
 * server checks the same, SAL-1). */
export const canOverridePrice = (s: Pick<PosSettings, "allowPriceOverride">, can: Can): boolean =>
  s.allowPriceOverride && can("sales:override_price");

// ── Quantities ────────────────────────────────────────────────────────────────────────────────

/** Whether a product is sold in fractions: its unit says so, or it is weighed (it has a scale code). */
export const soldInFractions = (p: { unit: string; extra?: Record<string, unknown> }, units: string[]): boolean =>
  units.includes(normalUnit(p.unit ?? "")) || !!p.extra?.scale_code;

/** `two`: «1,500» of what is sold in fractions, which may be 1.5 (TwoReadings asks). */
export type QtyIssue = "invalid" | "whole" | "two";

/** A typed quantity, exact: up to three decimals (Arabic digits too), whole for what is sold whole. */
export function readQty(text: string, fractions: boolean): { qty: string } | { issue: QtyIssue } {
  if (fractions && twoReadings(text)) return { issue: "two" };
  const v = readAmount(text);
  if (!v || v.lte(0) || v.gt(999_999_999)) return { issue: "invalid" };
  return fractions || v.isInteger() ? { qty: v.toString() } : { issue: "whole" };
}

/** One more or one less, never down to nothing (a line is deleted, not emptied). */
export function stepQty(qty: string, by: 1 | -1): string {
  const next = D(qty).plus(by);
  return next.gt(0) ? next.toString() : qty;
}

/** «2.5*6221…» in the scan box: the quantity, then the code. */
export function splitScan(typed: string): { times: string | null; code: string } {
  const m = /^([^*]+)\*(.+)$/.exec(typed.trim());
  return m ? { times: m[1], code: m[2].trim() } : { times: null, code: typed.trim() };
}

// ── Discounts ─────────────────────────────────────────────────────────────────────────────────

/** As typed. A percentage stays one, so it follows the quantity; the server is sent the amount. */
export interface Discount { kind: "percent" | "amount"; value: string }

const cents = (v: Decimal): Decimal => v.toDecimalPlaces(2, Decimal.ROUND_HALF_UP);

/** What a discount takes off `amount`, to the piastre, never more than all of it. */
export function discountOf(d: Discount | null | undefined, amount: Decimal): Decimal {
  if (!d) return D(0);
  return Decimal.min(cents(d.kind === "percent" ? amount.times(d.value).div(100) : D(d.value)), cents(amount));
}

/** A discount in pounds above what it comes off: refused, not cut down to all of it. */
export const tooMuch = (d: Discount | null | undefined, amount: Decimal): boolean => d?.kind === "amount" && D(d.value).gt(cents(amount));

/** A typed discount: «10%» or «10٪» is a percentage whatever `kind` is chosen; empty or 0 is none. */
export function readDiscount(text: string, kind: Discount["kind"]): { discount: Discount | null } | { issue: "invalid" } {
  const percent = /[%٪]/.test(text);
  const bare = text.replace(/[%٪]/g, "").trim();
  if (!bare) return { discount: null };
  const v = readAmount(bare, 2);
  const as = percent ? "percent" : kind;
  if (!v || (as === "percent" && v.gt(100))) return { issue: "invalid" };
  return { discount: v.isZero() ? null : { kind: as, value: v.toString() } };
}

/** The most a role may take off `lines` (quantity × price), as the server works it out
 * (sales/services/discounts.py): each line to the piastre, and the whole. */
export function mostOff(amounts: Decimal[], max: Decimal.Value): Decimal {
  const each = amounts.reduce((s, a) => s.plus(cents(a.times(max).div(100))), D(0));
  return Decimal.max(each, cents(amounts.reduce((s, a) => s.plus(a), D(0)).times(max).div(100)));
}

/** Whether the sale is within the role's maximum; else the line over it, or the whole sale. */
export function overLimit(lines: { name: string; amount: Decimal; off: Decimal }[], whole: Decimal, max: Decimal.Value): { name: string | null } | null {
  const line = lines.find((l) => l.off.gt(cents(l.amount.times(max).div(100))));
  if (line) return { name: line.name };
  return lines.reduce((s, l) => s.plus(l.off), whole).gt(mostOff(lines.map((l) => l.amount), max)) ? { name: null } : null;
}

// ── Cart lines ────────────────────────────────────────────────────────────────────────────────

/** `price_from`: a service whose price is where it starts from; what it costs this time is typed. */
export interface PricedProduct { retail_price: string; wholesale_price: string; price_from?: boolean }
export interface Line<P extends PricedProduct = PricedProduct> { product: P; qty: string; discount?: Discount | null; price?: string }

/** The unit it is sold by, as the shelf says it: a service once written in Products is often left in pieces. */
export const unitSaid = (p: { kind?: string; unit: string }): string => (p.kind === "service" && p.unit === "قطعة" ? "خدمة" : p.unit);

/** The product's price: wholesale in wholesale mode when it has one, else retail. */
export function listedPrice(p: PricedProduct, mode: "retail" | "wholesale"): Decimal {
  return mode === "wholesale" && D(p.wholesale_price || "0").gt(0) ? D(p.wholesale_price) : D(p.retail_price || "0");
}

/** Whether anyone has priced it: 0 is how a price that was never set is stored, and the server doesn't sell it. */
export const hasPrice = (p: PricedProduct, mode: "retail" | "wholesale"): boolean => cents(listedPrice(p, mode)).gt(0);

/** The lines the server would refuse because they charge nothing: `unpriced`, whose product has no price, and
 * `free`, put at 0 by hand. */
export function chargingNothing<P extends PricedProduct & { name: string }>(cart: Line<P>[], mode: "retail" | "wholesale", override: boolean) {
  const nothing = cart.filter((l) => cents(linePrice(l, mode, override)).lte(0));
  const names = (priced: boolean) => nothing.filter((l) => hasPrice(l.product, mode) === priced).map((l) => l.product.name);
  return { unpriced: names(false), free: names(true) };
}

/** The price a line is sold at: the one typed (when allowed, or from where a service starts up) or the product's. */
export function linePrice(l: Line, mode: "retail" | "wholesale", override: boolean): Decimal {
  const listed = listedPrice(l.product, mode);
  if (l.price !== undefined && l.price !== "" && Number.isFinite(Number(l.price)) && Number(l.price) >= 0
    && (override || (!!l.product.price_from && D(l.price).gte(listed)))) return D(l.price);
  return listed;
}

export const lineAmount = (l: Line, mode: "retail" | "wholesale", override: boolean): Decimal =>
  linePrice(l, mode, override).times(l.qty);

export function lineTotal(l: Line, mode: "retail" | "wholesale", override: boolean): Decimal {
  const amount = lineAmount(l, mode, override);
  return amount.minus(discountOf(l.discount, amount));
}

/** Whether a line is sold at another price than the product's. */
export const priceChanged = (l: Line, mode: "retail" | "wholesale", override: boolean): boolean =>
  !linePrice(l, mode, override).eq(listedPrice(l.product, mode));

// ── Paying without a shift (require_active_shift) ─────────────────────────────────────────────

export interface PaymentGate { canPay: boolean; cashAllowed: boolean; message: string | null }

export const SHIFT_REQUIRED = "إعدادات نقطة البيع تشترط وردية مفتوحة للبيع — افتح وردية أولاً";
export const CASH_NEEDS_SHIFT = "لا توجد وردية مفتوحة: يُقبل الدفع بالمحفظة أو البنك أو الآجل فقط — النقدي يحتاج وردية";

/** `hasShift` undefined: still loading. Cash always needs the user's open shift in the branch;
 * with require_active_shift on, every sale does. */
export function paymentGate(hasShift: boolean | undefined, requireActiveShift: boolean): PaymentGate {
  if (hasShift === undefined) return { canPay: false, cashAllowed: false, message: null };
  if (hasShift) return { canPay: true, cashAllowed: true, message: null };
  if (requireActiveShift) return { canPay: false, cashAllowed: false, message: SHIFT_REQUIRED };
  return { canPay: true, cashAllowed: false, message: CASH_NEEDS_SHIFT };
}

/** A gap below this between the total and what was received is rounding: the server's own number too
 * (sales/services/sales.py, ROUNDING_BELOW). */
export const ROUNDING_BELOW = 1;

export interface PaidPart { method: string; amount: string; wallet_id?: string; safe_id?: string }

/** A sale that isn't on credit, by what was received. Nothing typed is the exact total. A gap of piastres is a
 * rounding discount; a bigger one is `short`, and can't be confirmed. `change` comes out of the cash; `extra`
 * is what a wallet or a bank would pay over the total, which nothing gives back. */
export function settle(typed: string, split: PaidPart[], total: Decimal): { due: Decimal; change: Decimal; rounding: Decimal; short: Decimal; extra: Decimal } {
  const none = D(0);
  if (!typed && !split.length) return { due: total, change: none, rounding: none, short: none, extra: none };
  const sum = (parts: PaidPart[]) => parts.reduce((s, p) => s.plus(D(p.amount || "0")), none);
  const cash = D(typed || "0").plus(sum(split.filter((p) => p.method === "cash")));
  const other = sum(split.filter((p) => p.method !== "cash"));
  const received = cash.plus(other);
  const gap = total.minus(received);
  const rounding = received.gt(0) && gap.gt(0) && gap.lt(ROUNDING_BELOW) ? gap : none;
  return {
    due: total.minus(rounding), rounding, short: gap.gt(0) && rounding.isZero() ? gap : none,
    change: Decimal.max(0, gap.neg()), extra: Decimal.max(0, other.minus(total)),
  };
}

/** A split payment as it is recorded: all the cash in one line, less the change, then the other ways. */
export function paidParts(typed: string, split: PaidPart[], change: Decimal): PaidPart[] {
  const cash = split.reduce((s, p) => (p.method === "cash" ? s.plus(D(p.amount || "0")) : s), D(typed || "0")).minus(change);
  return [{ method: "cash", amount: cash.toFixed(2) }, ...split.filter((p) => p.method !== "cash")]
    .filter((p) => D(p.amount || "0").gt(0)).map((p) => ({ ...p, amount: D(p.amount).toFixed(2) }));
}

/** The discount on the whole sale that brings its total down by `gap`. With prices excluding VAT it comes off
 * before the VAT, and is rounded down: the piastre left over is rounding. */
export const gapDiscount = (gap: Decimal, whole: Decimal, afterDiscounts: Decimal, total: Decimal): Discount => ({
  kind: "amount", value: whole.plus(gap.times(Decimal.min(1, afterDiscounts.div(total))).toDecimalPlaces(2, Decimal.ROUND_DOWN)).toFixed(2),
});

/** What the amount box holds until the cashier types in it: in cash, what the other ways leave of the total, so
 * none of it is ever change; nothing on credit, where what is typed is a down payment. */
export function openingAmount(credit: boolean, total: Decimal, cashAllowed: boolean, split: PaidPart[] = []): string {
  const left = split.reduce((s, p) => s.minus(D(p.amount || "0")), total);
  return credit || !cashAllowed || (split.length && left.lte(0)) ? "" : left.toFixed(2);
}

/** A sale on credit: what is paid now, and what the customer owes for it. A down payment that covers it all
 * isn't credit (the server refuses it too). */
export function creditParts(typed: string, total: Decimal): { down: Decimal; owed: Decimal; paidInFull: boolean } {
  const down = D(typed || "0");
  return { down, owed: Decimal.max(0, total.minus(down)), paidInFull: down.gt(0) && down.gte(total) };
}

// ── The drawer ────────────────────────────────────────────────────────────────────────────────

export const TX_LABEL: Record<string, string> = {
  sale: "بيع",
  return: "مرتجع",
  expense: "مصروف",
  deposit: "إيداع",
  withdrawal: "سحب",
  revenue_delivery: "توريد إلى خزنة",
};

export const MANUAL_TYPES = ["deposit", "expense", "withdrawal"] as const;

/** Money into the drawer (+) or out of it (−). */
export const txIn = (type: string): boolean => type === "sale" || type === "deposit";

export interface DrawerTx { id: string; type: string; ref_id: string | null; cancelled_at: string | null; held_payment_id?: string | null }

/** Money taken before there is a bill, and given back: a deposit and a withdrawal by their type. */
export const HELD_LABEL = { taken: "اتاخد قبل الفاتورة", back: "اترجع للعميل" } as const;
export const txLabel = (tx: Pick<DrawerTx, "type" | "held_payment_id">): string =>
  tx.held_payment_id ? HELD_LABEL[txIn(tx.type) ? "taken" : "back"] : TX_LABEL[tx.type] ?? tx.type;

/** Who approves at the counter (closing with a manager, revenue delivery) and cancels drawer
 * rows: `supervise`, or a manager flag with `shifts` (the server's can_approve). */
export const canApprove = (isManager: boolean, can: Can): boolean => can("supervise") || (isManager && can("shifts"));

/** A row can be cancelled when it was entered by hand, isn't cancelled, its shift is open and the
 * user approves at the counter; sales and returns are changed through their invoice, and money taken
 * before a bill through what it was taken for. */
export const canCancelTx = (tx: DrawerTx, shiftOpen: boolean, approver: boolean): boolean =>
  approver && shiftOpen && !tx.ref_id && !tx.held_payment_id && !tx.cancelled_at && (MANUAL_TYPES as readonly string[]).includes(tx.type);

/** The count against what the drawer should hold: shortage (−), surplus (+) or none. */
export function closeDifference(counted: string, expected: string | number): { value: Decimal; label: string } | null {
  const value = readMoney(counted).amount?.minus(D(expected));
  if (!value) return null;
  return { value, label: value.isZero() ? "مطابق" : value.lt(0) ? "عجز" : "زيادة" };
}

/** What stays for the next shift: between zero and the count (POS-5). */
export function nextDayIssue(counted: string, keep: string): string | null {
  const { amount, unread } = readMoney(keep);
  if (unread) return UNREAD;
  const count = readMoney(counted).amount;
  return amount && count && amount.gt(count) ? "المبلغ المتروك أكبر من الرصيد المعدود" : null;
}

const ITEMS = ["صنف واحد", "صنفين", "{n} أصناف", "{n} صنف"];
/** How many products a cart has: «صنف واحد», «3 أصناف», «11 صنف». */
export const itemCount = (n: number, tf: (ar: string, vars: { n: number }) => string) => tf(ITEMS[countForm(n)], { n });
