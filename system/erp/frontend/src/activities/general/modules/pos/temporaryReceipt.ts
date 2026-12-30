// The receipt of a sale made without a connection, printed from the device on the shop's own receipt: the
// server's page with no sale on it (GET /sales/receipt/blank) is kept, and the sale is written into it here with
// the parts of app/platform/printing/receipt.py. tests/receipt_cases.json holds both to the same page.
import Decimal from "decimal.js";
import { D } from "@/lib/format";
import { unitName } from "@app/lib/unitName";
import { standsApart } from "@app/lib/unitWords";
import type { PaidPart } from "./lib";

export interface BlankReceipt {
  lang: string; width_mm: number; currency: string; page: string;
  words: Record<"temporary" | "temporary_void" | "gross" | "subtotal" | "less" | "rounding" | "vat" | "total" | "owed_by" | "owed" | "customer" | "off" | "am" | "pm", string>
    & { how: Record<string, string> };
}

export interface SoldLine { name: string; qty: string; unit: string; price: string; less: string }
/** The sale as its receipt tells it, kept with it on the device. */
export interface Sold {
  at: string; seller: string; branch: string; customer: string; lines: SoldLine[];
  /** Taken off the lines and the sale, and the piastres dropped. */
  less: string; rounding: string;
  /** The VAT added on top of the prices; 0 when they include it. */
  vat: string;
  total: string; ways: [method: string, amount: string][]; owed: string;
}

const SOLD = "<!--sold-->";
const ZONE = "Africa/Cairo";

/** «T-4F2A-91C7», from the id the sale keeps on the server: searching for either number finds it. */
export function temporaryNumber(localId: string): string {
  const first = localId.replaceAll("-", "").slice(0, 8).toUpperCase();
  return `T-${first.slice(0, 4)}-${first.slice(4)}`;
}

const ESCAPED: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#x27;" };
const h = (s: string) => s.replace(/[&<>"']/g, (c) => ESCAPED[c]);
const grouped = (whole: string) => whole.replace(/\B(?=(\d{3})+$)/g, ",");

function amount(value: string | Decimal): string {
  const v = D(value).toDecimalPlaces(2, Decimal.ROUND_HALF_EVEN);
  const [whole, part] = v.abs().toFixed(2).split(".");
  return `<bdi class="m">${v.lt(0) ? "−" : ""}${grouped(whole)}.${part}</bdi>`;
}

function quantity(value: string | Decimal): string {
  const [whole, part] = D(value).toDecimalPlaces(3, Decimal.ROUND_HALF_EVEN).toFixed().split(".");
  return grouped(whole) + (part ? `.${part}` : "");
}

/** «5%» when the discount is a whole percentage, to the cent. */
function percent(part: Decimal, of: Decimal): string {
  if (part.lte(0) || of.lte(0)) return "";
  const whole = part.times(100).div(of).toDecimalPlaces(0, Decimal.ROUND_HALF_UP);
  return of.times(whole).div(100).toDecimalPlaces(2, Decimal.ROUND_HALF_UP).eq(part) ? `${whole.toFixed()}%` : "";
}

// Before the price where the unit has a «×» of its own: «30 × كرتونة 24 بسعر 96.00».
const AT: Record<string, string> = { ar: "بسعر", en: "at" };
/** What follows the count: its unit, if it says something, and what stands before the price. */
function unitOf(line: SoldLine, lang: string): { of: string; at: string } {
  const typed = line.unit.trim(), said = typed === "عدد" ? "" : unitName(typed === "Piece" ? "قطعة" : typed, lang === "en", line.qty);
  return standsApart(said) ? { of: ` × <bdi>${h(said)}</bdi>`, at: AT[lang] } : { of: said && ` ${h(said)}`, at: "×" };
}

function moment(at: string, words: BlankReceipt["words"], lang: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: ZONE, day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
    .formatToParts(new Date(at));
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  const hour = Number(get("hour"));
  return `${get("day")}/${get("month")}/${get("year")}${lang === "en" ? ", " : "، "}${hour % 12 || 12}:${get("minute")} ${hour >= 12 ? words.pm : words.am}`;
}

function itemRow(line: SoldLine, blank: BlankReceipt): string {
  const gross = D(line.qty).times(line.price), less = D(line.less), { of, at } = unitOf(line, blank.lang);
  const name = `<b dir="auto">${h(line.name)}</b>`, total = `<em>${amount(gross.minus(less))}</em>`;
  if (D(line.qty).eq(1) && less.isZero() && !of) return `<li><div class="one">${name}${total}</div></li>`;
  const off = less.isZero() ? "" : `<i> · </i><span class="less">${blank.words.off} ${percent(less, gross) || amount(less)}</span>`;
  return `<li>${name}<p><span><bdi class="m">${quantity(line.qty)}</bdi>${of} ${at} ${amount(line.price)}${off}</span>${total}</p></li>`;
}

/** What it is, its lines and its sums. */
export function soldParts(sold: Sold, number: string, blank: BlankReceipt): string {
  const w = blank.words;
  const under = [
    [moment(sold.at, w, blank.lang), sold.seller && `<bdi>${h(sold.seller)}</bdi>`].filter(Boolean).join(" · "),
    h(sold.branch), sold.customer && D(sold.owed).isZero() ? `${h(w.customer)}: ${h(sold.customer)}` : "",
  ];
  const before = sold.lines.reduce((s, l) => s.plus(D(l.qty).times(l.price)), D(0));
  const above: [string, Decimal][] = ([[w.less, D(sold.less).neg()], [w.rounding, D(sold.rounding).neg()], [w.vat, D(sold.vat)]] as [string, Decimal][])
    .filter(([, value]) => !value.isZero());
  if (above.length) above.unshift([D(sold.less).isZero() ? w.subtotal : w.gross, before]);
  const after: [string, string, boolean?][] = sold.ways.map(([method, value]) => [w.how[method] ?? method, value]);
  if (D(sold.owed).gt(0)) after.push([sold.customer ? w.owed_by.replace("{customer}", () => sold.customer) : w.owed, sold.owed, true]);
  const row = (name: string, value: string | Decimal, owed?: boolean) => `<div${owed ? " class=owed" : ""}><span>${h(name)}</span>${amount(value)}</div>`;
  return `<section class="about"><h1>${h(w.temporary)} <bdi class="m" dir="ltr">${h(number)}</bdi></h1>${under.filter(Boolean).map((x) => `<p>${x}</p>`).join("")}`
    + `<p class="void">${h(w.temporary_void)}</p></section>`
    + `<ul class="items">${sold.lines.map((l) => itemRow(l, blank)).join("")}</ul>`
    + `<section class="sums">${above.map((r) => row(...r)).join("")}<div class="grand"><span>${h(w.total)}</span><b>${amount(sold.total)} <small>${h(blank.currency)}</small></b></div>`
    + `${after.map((r) => row(...r)).join("")}</section>`;
}

/** The cart and its payment as the receipt tells them. */
export function soldFrom({ lines, sums, payment, ...about }: {
  at: string; seller?: string; branch?: string; customer?: string; lines: SoldLine[];
  sums: { goods: Decimal; whole: Decimal; off: Decimal; vat: { gross: Decimal } };
  payment: { due: Decimal; cash: Decimal; isCredit: boolean; onCredit: { owed: Decimal }; request: { wallet_id: string | null; payments?: PaidPart[] } };
}): Sold {
  const { due, isCredit, request } = payment;
  const ways = request.payments?.map((p) => [p.method, p.amount] as [string, string])
    ?? (isCredit ? [["cash", payment.cash.toFixed(2)]] : [[request.wallet_id ? "wallet" : "cash", due.toFixed(2)]]) as [string, string][];
  return {
    at: about.at, seller: about.seller ?? "", branch: about.branch ?? "", customer: about.customer ?? "", lines,
    less: sums.off.toFixed(2), rounding: sums.vat.gross.minus(due).toFixed(2), vat: sums.vat.gross.minus(sums.goods.minus(sums.whole)).toFixed(2),
    total: due.toFixed(2), ways: ways.filter(([method, value]) => method !== "credit" && D(value).gt(0)), owed: isCredit ? payment.onCredit.owed.toFixed(2) : "0.00",
  };
}

/** Prints it in `win`, a tab opened inside the click. The page's own script can't run from here, so this
 * does its work: the roll's length once the logo and the fonts are in, the print dialog, then the tab closes. */
export async function printTemporary(win: Window, sold: Sold, localId: string, blank: BlankReceipt): Promise<void> {
  const doc = win.document;
  doc.open();
  const laidOut = new Promise((done) => win.addEventListener("load", done, { once: true }));
  doc.write(blank.page.replace(SOLD, () => soldParts(sold, temporaryNumber(localId), blank)));
  doc.close();
  if (doc.readyState !== "complete") await laidOut;
  await doc.fonts?.ready;
  const mm = Math.ceil((doc.body.getBoundingClientRect().height * 25.4) / 96) + 1;
  const page = doc.getElementById("page");
  if (page) page.textContent = `@page{size:${blank.width_mm}mm ${Math.max(mm, blank.width_mm + 1)}mm;margin:0}`;
  if (!/Android|iPhone|iPad/.test(navigator.userAgent)) win.addEventListener("afterprint", () => win.close());
  win.print();
}
