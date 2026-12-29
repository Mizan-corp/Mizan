// How the repair screens write a ticket: its stage's name and colour, its fields, and its dates.
import { stageName, type Stage } from "@app/framework/stages";
import { MASK, optionLabel, optionValue, type FieldDef } from "@app/lib/workspace";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { moneyText } from "@app/platform/site/money";
import type { OpenIn, Ticket, TicketPrice } from "./api";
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
  cancelled: "ملغي",
};

// Filter chips carry the short form so all eight fit on one row (mockup), for a standard stage
// the workspace didn't rename.
export const STEP_CHIPS: Record<string, string> = {
  received: "تم الاستلام",
  diagnosis: "الفحص",
  waiting_parts: "بانتظار قطع",
  repairing: "جار الإصلاح",
  ready: "جاهز",
  delivered: "تم التسليم",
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

/** What a request's fields hold, for its row: the values the team may see, by their labels. */
export function extraSummary(fields: FieldDef[], extra: Record<string, unknown> | undefined, lang: "ar" | "en"): string {
  if (!extra) return "";
  return fields
    .filter((f) => !f.sensitive && !f.hidden)
    .map((f) => {
      const value = extra[f.key];
      if (value === undefined || value === null || value === "" || value === MASK) return "";
      const named = (v: unknown) => {
        const o = (f.options ?? []).find((x) => optionValue(x) === v);
        return o ? optionLabel(o, lang) : String(v);
      };
      const text = Array.isArray(value) ? value.map(named).join(lang === "en" ? ", " : "، ") : typeof value === "boolean" ? (value ? "✓" : "✗") : named(value);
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
  kind: id === "received" ? "open" : id === "waiting_parts" ? "waiting" : id === "delivered" ? "done" : id === "cancelled" ? "cancelled" : "active",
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

/** The stage that hands the device over, when the ticket may move to it. `next`: it is the very next one. */
export function handOver(ticket: Ticket, stages: Stage[]): { stage: Stage; next: boolean } | null {
  const ladder = stages.filter((s) => !s.hidden && s.kind !== "cancelled");
  const at = ladder.findIndex((s) => s.id === currentKey(ticket));
  const done = ladder.findIndex((s, i) => i > at && s.kind === "done");
  if (done < 0 || !ticket.moves?.some((m) => m.id === ladder[done].id && m.how === "forward")) return null;
  return { stage: ladder[done], next: done === at + 1 };
}

export type Step = "price" | "message" | "answer" | "invoice" | "stage";

/** What the ticket needs next: the one button in the main colour. A step this person can't do is passed over. */
export function nextStep(ticket: Ticket, stages: Stage[], message: boolean, can: (permission: string) => boolean, canBill = false): Step | null {
  const open = !isClosed(ticket, stages);
  if (open && !ticket.price && can("repairs:price")) return "price";
  if (message) return "message";
  if (open && ticket.price?.state === "asked" && can("repairs:manage")) return "answer";
  // Ready to be handed over: its invoice does both.
  if (canBill && can("repairs:manage") && can("repairs:bill") && handOver(ticket, stages)?.next) return "invoice";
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

/** A repair's price as typed, as decimal text; null when it can't be read, or isn't one the shop can ask for. */
export function typedAmount(typed: string): string | null {
  const amount = readAmount(typed, 2);
  return amount?.gt(0) && amount.lt(1e10) ? amount.toString() : null;
}
