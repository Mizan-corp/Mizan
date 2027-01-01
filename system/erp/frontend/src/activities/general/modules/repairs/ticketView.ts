// How the repair screens write a ticket: its stage's name and colour, its fields, and its dates.
import { stageName, type Stage } from "@app/framework/stages";
import { MASK, optionLabel, optionValue, type FieldDef } from "@app/lib/workspace";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { moneyText } from "@app/platform/site/money";
import type { HeldMoney, OpenIn, Ticket, TicketBill, TicketPrice } from "./api";
import { dayMonth, formatTime, readAmount } from "@/lib/format";

// The standard ladder's words (app/platform/site/render.py TRACK_STEP_LABELS, ar), which are the
// site's standard repair ticket stages' names.
export const STEP_LABELS: Record<string, string> = {
  received: "تم الاستلام",
  diagnosis: "الفحص والتشخيص",
  waiting_parts: "بانتظار قطع غيار",
  repairing: "جارٍ الإصلاح",
  ready: "جاهز للاستلام",
  delivered: "تم التسليم",
  returned_unrepaired: "تم التسليم دون إصلاح",
  cancelled: "ملغي",
};

// Filter chips carry the short form so they fit on one row (mockup), for a standard stage
// the workspace didn't rename.
export const STEP_CHIPS: Record<string, string> = {
  received: "تم الاستلام",
  diagnosis: "الفحص",
  waiting_parts: "بانتظار قطع",
  repairing: "جار الإصلاح",
  ready: "جاهز",
  delivered: "تم التسليم",
  returned_unrepaired: "دون إصلاح",
  cancelled: "ملغي",
};

/** What the server said about a request it refused, in the page's language when the catalogue has it. */
export const said = (err: unknown, otherwise: string): string => t(err instanceof Error && err.message ? err.message : otherwise);

/** A link inside a line of text: the same 44 px under a finger, without moving the line. */
export const TOUCH_LINK = "pointer-coarse:relative pointer-coarse:after:absolute pointer-coarse:after:-inset-x-2 pointer-coarse:after:-inset-y-3.5";
/** Every button of these screens: 44 px where it is touched. */
export const TOUCH = "max-md:h-11 max-md:px-4 pointer-coarse:h-11 pointer-coarse:px-4";

type BadgeTone = "secondary" | "outline" | "warning" | "info" | "success" | "destructive";
const STEP_BADGE: Record<string, BadgeTone> = {
  received: "secondary",
  diagnosis: "outline",
  waiting_parts: "warning",
  repairing: "info",
  ready: "success",
  delivered: "secondary",
  returned_unrepaired: "secondary",
  cancelled: "destructive",
};
// Another set's stages by their kind.
const KIND_BADGE: Record<Stage["kind"], BadgeTone> = {
  open: "secondary",
  active: "info",
  waiting: "warning",
  done: "success",
  cancelled: "destructive",
};

export function badgeVariant(stages: Stage[], key: string): BadgeTone {
  const kind = stages.find((s) => s.id === key)?.kind;
  return STEP_BADGE[key] ?? (kind ? KIND_BADGE[kind] : "secondary");
}

/** A field's label on this screen. */
export function fieldLabel(field: FieldDef, lang: "ar" | "en"): string {
  return (lang === "en" && field.label_en) || field.label || field.key;
}

/** One field's value in words: its choices by name. */
export function fieldText(f: FieldDef, value: unknown, lang: "ar" | "en"): string {
  const named = (v: unknown) => {
    const o = (f.options ?? []).find((x) => optionValue(x) === v);
    return o ? optionLabel(o, lang) : String(v);
  };
  return Array.isArray(value) ? value.map(named).join(lang === "en" ? ", " : "، ") : typeof value === "boolean" ? (value ? "✓" : "✗") : named(value);
}

/** What a request's fields hold, for its row: the values the team may see, by their labels. */
export function extraSummary(fields: FieldDef[], extra: Record<string, unknown> | undefined, lang: "ar" | "en"): string {
  if (!extra) return "";
  return fields
    .filter((f) => !f.sensitive && !f.hidden)
    .map((f) => {
      const value = extra[f.key];
      if (value === undefined || value === null || value === "" || value === MASK) return "";
      const text = fieldText(f, value, lang);
      return text ? `${fieldLabel(f, lang)}: ${text}` : "";
    })
    .filter(Boolean)
    .join(" · ");
}

export function updatedLabel(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const today = new Date();
  const startOf = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((startOf(today) - startOf(d)) / 86_400_000);
  if (days === 0) {
    return tf("اليوم {time}", { time: formatTime(d) });
  }
  if (days === 1) return t("أمس");
  return dayMonth(d);
}

export function currentKey(row: Ticket): string {
  return row.stage ?? row.step_key;
}

/** The standard stages when an answer carries none (a server before stages). */
export const STANDARD: Stage[] = [...Object.keys(STEP_LABELS)].map((id) => ({
  id,
  name: STEP_LABELS[id],
  name_en: null,
  kind: id === "received" ? "open" : id === "waiting_parts" ? "waiting" : ["delivered", "returned_unrepaired"].includes(id) ? "done" : id === "cancelled" ? "cancelled" : "active",
  hidden: false,
}));

/** A stage as this workspace names it. One without its own English (the standard ladder before the
 * answer arrives) reads the catalogue's. */
export function ticketStageName(stages: Stage[], id: string, lang: "ar" | "en"): string {
  const label = stageName(stages, id, lang);
  return lang === "en" ? t(label) : label;
}

export const canCancel = (ticket: Ticket): boolean =>
  !ticket.cancelled && (!ticket.moves || ticket.moves.some((m) => m.how === "cancel"));
/** It can move or have its notes changed: it isn't closed for good. */
export const canChange = (ticket: Ticket): boolean =>
  !ticket.cancelled && (ticket.moves === undefined || ticket.moves.length > 0);

/** It is over: delivered, returned or cancelled. Its price and the answer to it stay as they are. */
export const isClosed = (ticket: Ticket, stages: Stage[]): boolean =>
  ticket.cancelled || ["done", "cancelled"].includes(stages.find((s) => s.id === currentKey(ticket))?.kind ?? "");

/** The device went back as it came: the stage is one that closes a ticket, and not the first, which hands a repair over. */
export const wentBackUnrepaired = (ticket: Ticket, stages: Stage[]): boolean => {
  const done = stages.filter((s) => s.kind === "done").findIndex((s) => s.id === currentKey(ticket));
  return !ticket.cancelled && done > 0;
};

/** Charged for the inspection alone: nothing is repaired. */
export const forInspection = (price: Pick<TicketPrice, "purpose"> | null | undefined): boolean => price?.purpose === "inspection";

/** Said before an inspection's invoice is made: a ticket has one, so it holds the repair's price until it is returned. */
export const INSPECTION_LAST = "الأحسن تعمل فاتورة الكشف في الآخر. لو اتعملت قبل ما تحدد سعر الإصلاح، لازم ترجّعها الأول.";

/** The inspection the customer agreed to pay for: the last one asked for (`prices`: the newest first), if they said yes to it.
 * A repair's price after it leaves it agreed. */
export const agreedInspection = (prices: TicketPrice[]): TicketPrice | null => {
  const last = prices.find(forInspection);
  return last?.state === "approved" ? last : null;
};

const NOTHING_HELD: HeldMoney = { total: "0.00", left: null, over: null, payments: [] };
/** What was paid before the invoice. */
export const heldOf = (bill: Pick<TicketBill, "held">): HeldMoney => bill.held ?? NOTHING_HELD;

/** What is left to pay of `price` once `held` is taken off it, or what is over of `held`. */
export function settle(price: string, held: string): { left: string; over: string | null } {
  const left = readAmount(price, 2)!.minus(readAmount(held, 2)!);
  return left.lt(0) ? { left: "0.00", over: left.neg().toFixed(2) } : { left: left.toFixed(2), over: null };
}

/** How much of `amount` given back was paid before the shop had Mizan, or null. It is given back last (sales, held.py). */
export function beforeIn(held: HeldMoney, amount: string): string | null {
  const here = held.payments.reduce((sum, p) => (p.paid_on ? sum : sum.plus(readAmount(p.left, 2)!)), readAmount("0", 2)!);
  const old = readAmount(amount, 2)!.minus(here);
  return old.gt(0) ? old.toFixed(2) : null;
}

/** The button that takes money before the invoice. */
export const takeWord = (price: TicketPrice | null | undefined): string => (forInspection(price) ? "استلم الكشف" : "استلم مقدم");

/** They said no to the repair's last price: nothing is left but the inspection, if they agreed to one. */
export const repairRefused = (prices: TicketPrice[]): boolean => prices.find((p) => !forInspection(p))?.state === "declined";

/** The stages a ticket goes through, in their order: those the shop shows, and a hidden one it still stands at. A cancel is an
 * action of its own. */
export const ladderOf = (stages: Stage[], at: string | undefined): Stage[] =>
  stages.filter((s) => s.kind !== "cancelled" && (!s.hidden || s.id === at));

/** Handing it over at `stage` ends its repair, so the shop may give a warranty on it: the first stage that closes a ticket, and
 * neither an inspection alone nor a price they refused (warranty.py, `repaired`). */
export const endsRepair = (ticket: Pick<Ticket, "price">, stages: Stage[], stage: string | undefined): boolean =>
  !!stage && stage === stages.find((s) => s.kind === "done")?.id && !forInspection(ticket.price) && ticket.price?.state !== "declined";

/** The stage that hands the device over, when the ticket may move to it: the first that closes it or, when only the
 * inspection is charged, the one after it, where the shop has one («تم التسليم دون إصلاح»). `next`: it is what comes now: the
 * very next stage or, for an inspection, whenever the repair was refused. Before that a repair may still follow it. */
export function handOver(ticket: Ticket, stages: Stage[], prices: TicketPrice[] = [], inspected = forInspection(ticket.price)): { stage: Stage; next: boolean } | null {
  const ladder = ladderOf(stages, currentKey(ticket));
  const at = ladder.findIndex((s) => s.id === currentKey(ticket));
  const over = ladder.filter((s, i) => i > at && s.kind === "done");
  const stage = (inspected && over[1]) || over[0];
  if (!stage || !ticket.moves?.some((m) => m.id === stage.id && m.how === "forward")) return null;
  return { stage, next: over[0] === ladder[at + 1] || (inspected && repairRefused(prices)) };
}

export type Step = "price" | "message" | "answer" | "invoice" | "stage";

/** What the ticket needs next: the one button in the main colour. A step this person can't do is passed over. */
export function nextStep(ticket: Ticket, stages: Stage[], message: boolean, can: (permission: string) => boolean, canBill = false, prices: TicketPrice[] = []): Step | null {
  const open = !isClosed(ticket, stages);
  if (open && !ticket.price && can("repairs:price")) return "price";
  if (message) return "message";
  if (open && ticket.price?.state === "asked" && can("repairs:manage")) return "answer";
  // Ready to be handed over: its invoice does both.
  if (canBill && can("repairs:manage") && can("repairs:bill") && handOver(ticket, stages, prices)?.next) return "invoice";
  return open && can("repairs:manage") && canChange(ticket) ? "stage" : null;
}

export const PRICE_STATE: Record<TicketPrice["state"], { label: string; tone: BadgeTone }> = {
  asked: { label: "مستني رد العميل", tone: "warning" },
  approved: { label: "العميل وافق", tone: "success" },
  declined: { label: "العميل رفض", tone: "destructive" },
};

/** Where the open tickets are: the home's cards, and the list one opens. */
export const OPEN_IN: Record<OpenIn, string> = {
  ready: "أجهزة جاهزة للاستلام",
  answer: "أجهزة مستنية رد العميل",
  workshop: "أجهزة في الورشة",
};

export const priceText = (price: Pick<TicketPrice, "amount" | "currency">, lang: "ar" | "en"): string =>
  moneyText(price.amount, lang, price.currency);

/** Two amounts together, as decimal text. */
export const sum = (a: string, b: string): string => readAmount(a, 2)!.plus(readAmount(b, 2)!).toFixed(2);

/** Of a repair's price, what is for the repair itself, without an inspection paid on top of it. */
export const repairPart = (price: Pick<TicketPrice, "amount" | "inspection">): string =>
  readAmount(price.amount, 2)!.minus(readAmount(price.inspection, 2) ?? 0).toFixed(2);

/** A repair's price as typed, as decimal text; null when it can't be read, or isn't one the shop can ask for. */
export function typedAmount(typed: string): string | null {
  const amount = readAmount(typed, 2);
  return amount?.gt(0) && amount.lt(1e10) ? amount.toString() : null;
}
