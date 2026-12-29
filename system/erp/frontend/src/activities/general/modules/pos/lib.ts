// The point of sale's and the shifts screen's rules, kept apart from the screens so they are
// tested: the workspace's POS settings, a cart line's price (the product's, or another one for
// those allowed), whether a sale can be paid without a shift, and the drawer's rows.
import Decimal from "decimal.js";
import { D } from "@/lib/format";
import { countForm } from "@app/lib/countForm";
import { parseNumber } from "../inventory/lib";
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

/** A unit as written by different people: «كيلو جرام» and «كيلوجرام», «م²» and «م2». */
export const normalUnit = (unit: string): string => unit.trim().toLowerCase()
  .replace(/[\u064B-\u0652\u0640.\s]/g, "").replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/²/g, "2").replace(/³/g, "3");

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

export type QtyIssue = "invalid" | "whole";

/** A typed quantity, exact: up to three decimals (Arabic digits too), whole for what is sold whole. */
export function readQty(text: string, fractions: boolean): { qty: string } | { issue: QtyIssue } {
  const v = parseNumber(text);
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
  const v = parseNumber(bare, 2);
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

export interface PricedProduct { retail_price: string; wholesale_price: string }
export interface Line<P extends PricedProduct = PricedProduct> { product: P; qty: string; discount?: Discount | null; price?: string }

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

/** The price a line is sold at: the one typed (when allowed) or the product's. */
export function linePrice(l: Line, mode: "retail" | "wholesale", override: boolean): Decimal {
  if (override && l.price !== undefined && l.price !== "" && Number.isFinite(Number(l.price)) && Number(l.price) >= 0) {
    return D(l.price);
  }
  return listedPrice(l.product, mode);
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

export interface PaidPart { method: string; amount: string; wallet_id?: string }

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

/** What the amount box holds when paying starts, or switches between cash and credit: the whole total in
 * cash; nothing on credit, where what is typed is a down payment. */
export const openingAmount = (credit: boolean, total: Decimal, cashAllowed: boolean): string =>
  credit || !cashAllowed ? "" : total.toFixed(2);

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

export interface DrawerTx { id: string; type: string; ref_id: string | null; cancelled_at: string | null }

/** Who approves at the counter (closing with a manager, revenue delivery) and cancels drawer
 * rows: `supervise`, or a manager flag with `shifts` (the server's can_approve). */
export const canApprove = (isManager: boolean, can: Can): boolean => can("supervise") || (isManager && can("shifts"));

/** A row can be cancelled when it was entered by hand, isn't cancelled, its shift is open and the
 * user approves at the counter; sales and returns are changed through their invoice. */
export const canCancelTx = (tx: DrawerTx, shiftOpen: boolean, approver: boolean): boolean =>
  approver && shiftOpen && !tx.ref_id && !tx.cancelled_at && (MANUAL_TYPES as readonly string[]).includes(tx.type);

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

const CUT = {
  expired_qty: ["واحد منتهي", "اتنين منتهيين", "{n} منتهيين", "{n} منتهي"],
  held_qty: ["واحد محجوز", "اتنين محجوزين", "{n} محجوزين", "{n} محجوز"],
} as const;
export interface NotForSale { expired_qty?: string | number | null; held_qty?: string | number | null }

/** What of a product's stock can't be sold: «3 منتهيين، و2 محجوزين»; empty when all of it can. */
export function notForSale(p: NotForSale, tf: (ar: string, vars: { n: string }) => string): string {
  return (["expired_qty", "held_qty"] as const).flatMap((why) => {
    const n = D(p[why]);
    return n.gt(0) ? [tf(CUT[why][n.isInteger() ? countForm(n.toNumber()) : 3], { n: n.toString() })] : [];
  }).join(tf("، و", { n: "" }));
}

/** A quantity that can be sold, and beside it what can't: «8 علبة، و3 منتهيين». */
export const forSale = (left: string, p: NotForSale, tf: (ar: string, vars: { n: string }) => string): string =>
  [left, notForSale(p, tf)].filter(Boolean).join(tf("، و", { n: "" }));

const ITEMS = ["صنف واحد", "صنفين", "{n} أصناف", "{n} صنف"];
/** How many products a cart has: «صنف واحد», «3 أصناف», «11 صنف». */
export const itemCount = (n: number, tf: (ar: string, vars: { n: number }) => string) => tf(ITEMS[countForm(n)], { n });
