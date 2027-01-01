import type { ReactNode } from "react";
import { Minus, Plus, Trash2, WifiOff } from "lucide-react";
import { cn } from "@/lib/utils";
import { D, formatTime, qty } from "@/lib/format";
import { type CountForms, countForm } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import type { Kind, Named, OrderLine, Share } from "../ordersApi";
import { plain } from "./setupParts";
import "../orderStrings";

export { plain };

const MINUTES: CountForms = ["دقيقة", "دقيقتين", "{n} دقايق", "{n} دقيقة"];
const PEOPLE: CountForms = ["فرد واحد", "فردين", "{n} أفراد", "{n} فرد"];
const HOURS: CountForms = ["ساعة", "ساعتين", "{n} ساعات", "{n} ساعة"];
const HOURS_AND: CountForms = ["ساعة و{m} د", "ساعتين و{m} د", "{n} ساعات و{m} د", "{n} ساعة و{m} د"];
const ORDERS: CountForms = ["طلب واحد", "طلبين", "{n} طلبات", "{n} طلب"];

/** Facts side by side. Each reads its own way, so an Arabic name on an English page leaves the number beside it where it is. */
export const beside = (...facts: (string | number | false | null | undefined)[]) => facts.filter(Boolean).map((x) => `\u2068${x}\u2069`).join(" · ");

export function useOrderWords() {
  const { t, tf } = useErpText();
  const say = (forms: CountForms, n: number, m = 0) => tf(forms[countForm(n)], { n, m });
  return {
    people: (n: number) => say(PEOPLE, n),
    orders: (n: number) => say(ORDERS, n),
    /** Whole minutes between two of the server's times. */
    since: (from: string, now: string) => {
      const n = Math.max(0, Math.floor((Date.parse(now) - Date.parse(from)) / 60_000));
      return n < 1 ? t("دلوقتي") : n < 60 ? say(MINUTES, n) : say(n % 60 ? HOURS_AND : HOURS, Math.floor(n / 60), n % 60);
    },
    title: (o: { kind: Kind; table: string | null; number: number }) =>
      (o.kind === "table" ? tf("ترابيزة {name}", { name: o.table ?? "" }) : o.kind === "takeaway" ? tf("تيك أواي {n}", { n: o.number }) : tf("توصيل {n}", { n: o.number })),
  };
}

export function QtyStep({ value, name, onStep, tight }: { value: number; name: string; onStep: (by: number) => void; tight?: boolean }) {
  const { tf } = useErpText();
  const side = "grid h-11 w-11 place-items-center text-primary outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40";
  return (
    <div role="group" aria-label={name} className="flex w-fit shrink-0 items-center rounded-lg border border-input bg-card">
      <button type="button" className={side} aria-label={tf("قلّل {name}", { name })} onClick={() => onStep(-1)}>{value === 1 ? <Trash2 className="size-5" /> : <Minus className="size-5" />}</button>
      <output className={cn("num text-center font-bold", tight ? "min-w-6" : "min-w-9")}>{value}</output>
      <button type="button" className={side} aria-label={tf("زوّد {name}", { name })} onClick={() => onStep(1)}><Plus className="size-5" /></button>
    </div>
  );
}

const NTH = ["الأول", "التاني", "التالت", "الرابع", "الخامس", "السادس"];
/** The first, the second… who paid of a bill. */
export function useNth() {
  const { t, tf } = useErpText();
  return { nth: (n: number) => (n <= NTH.length ? t(NTH[n - 1]) : tf("رقم {n}", { n })) };
}

/** A line in the reader's language: its dish, and what goes under it. */
export function useLineWords() {
  const { t, named } = useErpText();
  return {
    dish: (x: Named) => named(x.name, x.name_en),
    under: (picked: Named[], note?: string | null) => [...picked.map((o) => named(o.name, o.name_en)), note].filter(Boolean).join(t("، ")),
  };
}

/** What the kitchen already has. `onCancel`: who may cancel presses the line's button. `othersCan`: who may not is told once who does. */
export function SentLines({ lines, shares, onCancel, othersCan }: { lines: OrderLine[]; shares?: Share[]; onCancel?: (line: OrderLine) => void; othersCan?: boolean }) {
  const { t, tf } = useErpText();
  const line = useLineWords();
  const { nth } = useNth();
  /** Whoever had paid before it was added: it is on nobody's share. */
  const after = (x: OrderLine) => shares?.filter((s) => Date.parse(s.taken_at) < Date.parse(x.sent_at)).at(-1);
  const first = lines.find((x) => x.state !== "cancelled");
  return (
    <ul className="divide-y divide-border/70">
      {lines.map((x) => {
        const off = x.state === "cancelled";
        const more = line.under(x.options, x.note);
        return (
          <li key={x.id} className="flex items-start gap-3 py-2.5">
            <b className={cn("num min-w-6 text-center", off && "text-muted-foreground line-through")}>{qty(x.qty)}</b>
            <span className="min-w-0 flex-1">
              <span className={cn("block font-medium wrap-break-word", off && "text-muted-foreground line-through")}><bdi>{line.dish(x)}</bdi></span>
              {more && <span className="block text-sm text-muted-foreground wrap-break-word"><bdi>{more}</bdi></span>}
              {!off && after(x) && <span className="block text-sm font-medium text-success-ink">{tf("اتضافت بعد ما {who} دفع", { who: nth(after(x)!.number) })}</span>}
              {off && <span className="block text-sm text-destructive-ink">{tf("اتلغى: {why}", { why: x.cancel_reason ?? "" })}{x.cancelled_by && ` (${x.cancelled_by})`}</span>}
              {!off && onCancel && <button type="button" className="-ms-2 h-11 min-w-11 rounded-lg px-2 text-start text-sm font-medium text-primary hover:underline" aria-label={tf("إلغاء {name}", { name: line.dish(x) })} onClick={() => onCancel(x)}>{t("إلغاء")}</button>}
              {othersCan && x === first && <span className="block pt-1 text-sm text-muted-foreground">{t("الإلغاء بعد ما الأكل يوصل المطبخ من المدير أو الكاشير")}</span>}
            </span>
            {!off && <span className="num font-semibold">{plain(D(x.price).times(D(x.qty)).toFixed(2))}</span>}
          </li>
        );
      })}
    </ul>
  );
}

/** No connection: what is on the screen, and how old it is. */
export function Stale({ said, now }: { said: string; now: string }) {
  const { tf } = useErpText();
  return (
    <p role="status" className="flex items-center gap-2 bg-warning/20 px-4 py-2.5 font-medium text-warning-ink">
      <WifiOff className="size-5 shrink-0" aria-hidden />{tf(said, { time: formatTime(now) })}
    </p>
  );
}

/** The order stands beside its list or its menu. */
export const wide = () => window.matchMedia("(min-width: 64rem)").matches;

export const mainButton = "flex min-h-14 w-full items-center justify-center gap-3 rounded-xl px-5 text-lg font-bold outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:bg-secondary disabled:text-muted-foreground lg:min-h-16 lg:text-xl";
export const filled = "bg-primary text-primary-foreground hover:bg-primary-hover";
export const outlined = "border-2 border-primary bg-card text-primary hover:bg-primary/6";

export function Tabs({ label, children }: { label: string; children: ReactNode }) {
  return <div role="tablist" aria-label={label} className="flex gap-1 overflow-x-auto [scrollbar-width:none]">{children}</div>;
}
export function Tab({ on, onPick, children }: { on: boolean; onPick: () => void; children: ReactNode }) {
  return (
    <button type="button" role="tab" aria-selected={on} onClick={onPick}
            className={cn("h-11 shrink-0 rounded-lg px-4 font-semibold whitespace-nowrap outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40", on ? "bg-foreground text-background" : "text-muted-foreground hover:bg-accent")}>
      {children}
    </button>
  );
}
