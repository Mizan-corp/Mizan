// The point of sale's and the shifts screen's rules, kept apart from the screens so they are
// tested: the workspace's POS settings, a cart line's price (the product's, or another one for
// those allowed), whether a sale can be paid without a shift, and the drawer's rows.
import Decimal from "decimal.js";
import { D } from "@/lib/format";
import { parseNumber } from "../inventory/lib";

export type Can = (perm: string) => boolean;

// ── Settings (manifest settings_schema; the server enforces the first two) ────────────────────

export interface PosSettings {
  requireActiveShift: boolean;
  allowPriceOverride: boolean;
  autoPrintReceipt: boolean;
  enableQuickNumpad: boolean;
  /** Units sold in fractions (2.5 metres), normalised; every other unit is sold whole. */
  fractionalUnits: string[];
}

/** Until the settings are read, and the manifest's own default. */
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

/** The values of GET /modules/pos/settings, with the manifest's defaults. */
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

/** What is typed in an amount box, as a number can be read from it at every key: Arabic digits become Latin,
 * and what isn't part of an amount is left out. */
export function typedAmount(raw: string): string {
  const s = raw.replace(/[٠-٩]/g, (c) => String(c.charCodeAt(0) - 0x660)).replace(/[۰-۹]/g, (c) => String(c.charCodeAt(0) - 0x6f0))
    .replace(/٫/g, ".").replace(/[^\d.]/g, "");
  const [whole, ...rest] = s.split(".");
  return rest.length ? `${whole || "0"}.${rest.join("").slice(0, 2)}` : whole;
}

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
  if (counted.trim() === "" || !Number.isFinite(Number(counted))) return null;
  const value = D(counted).minus(D(expected));
  return { value, label: value.isZero() ? "مطابق" : value.lt(0) ? "عجز" : "زيادة" };
}

/** What stays for the next shift: between zero and the count (POS-5). */
export function nextDayIssue(counted: string, keep: string): string | null {
  if (keep.trim() === "") return null;
  const k = Number(keep);
  if (!Number.isFinite(k) || k < 0) return "المبلغ المتروك في الدرج غير صحيح";
  if (Number.isFinite(Number(counted)) && k > Number(counted)) return "المبلغ المتروك أكبر من الرصيد المعدود";
  return null;
}
