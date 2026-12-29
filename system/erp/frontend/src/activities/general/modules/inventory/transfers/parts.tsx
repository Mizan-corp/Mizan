// The pieces the transfers' screens share; the panels, the head and the boxes are the stocktake's.
import type { ComponentProps, ReactNode } from "react";
import { ArrowLeft, ArrowRight, ChevronDown } from "lucide-react";
import { buttonVariants } from "@/components/kit/button";
import { cn } from "@/lib/utils";
import { TAP } from "../stocktake/parts";
import type { Place, Status as State } from "./api";
import { STATUS, useWords } from "./words";

const TONE: Partial<Record<State, string>> = {
  received: "bg-success/12 text-success-ink", short: "bg-warning/15 text-warning-ink", cancelled: "bg-muted text-muted-foreground",
};
export function Status({ of }: { of: State }) {
  const { t } = useWords();
  return <span className={cn("shrink-0 rounded-md px-2 py-1 text-xs font-medium", TONE[of] ?? "bg-chip text-chip-foreground")}>{t(STATUS[of])}</span>;
}

const ASKED = { pending: "مستني الموافقة", approved: "بيتجهّز", fulfilled: "اتبعت لك", cancelled: "اتلغى", refused: "اترفض" };
/** `mine`: whoever reads it asked for the goods, so they were sent to them. */
export function Asked({ of, mine }: { of: keyof typeof ASKED; mine: boolean }) {
  const { t } = useWords();
  return <span className={cn("shrink-0 rounded-md px-2 py-1 text-xs font-medium", of === "refused" || of === "cancelled" ? "bg-muted text-muted-foreground" : "bg-chip text-chip-foreground")}>{t(of === "fulfilled" && !mine ? "اتبعت" : ASKED[of])}</span>;
}

export function Route({ from, to }: { from: Place; to: Place }) {
  const { place, en } = useWords();
  const Go = en ? ArrowRight : ArrowLeft;
  return <b className="flex flex-wrap items-center gap-x-2 font-semibold leading-snug"><span>{place(from)}</span><Go className="size-4 shrink-0 text-muted-foreground" aria-hidden /><span>{place(to)}</span></b>;
}

/** A row that asks for something: what it is, and its button (under it on a phone). */
export function Card({ title, text, children }: { title: ReactNode; text: ReactNode; children: ReactNode }) {
  return (
    <li className="grid gap-3 border-line px-4 py-3.5 md:grid-cols-[minmax(0,1fr)_auto] md:items-center md:px-5 [&+&]:border-t">
      <div className="min-w-0 [overflow-wrap:anywhere]">{title}<p className="mt-0.5 text-[13px] leading-relaxed text-muted-foreground">{text}</p></div>
      {children}
    </li>
  );
}
/** A quiet action, as wide as its words. */
export const QUIET = cn(buttonVariants({ variant: "ghost" }), TAP, "text-primary");

export const FIELD = "h-12 text-base md:h-10 md:text-sm";
export const QTY = "h-12 w-20 text-center text-base tabular-nums md:h-10 md:w-20 md:text-sm";
export const PICK = "h-12 w-full appearance-none rounded-lg border border-input bg-card px-3 text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:h-10 md:text-sm";

/** A list to choose from, with an arrow as far from its edge as the text is from the other. */
export function Pick({ className, children, ...rest }: ComponentProps<"select">) {
  return (
    <span className="relative block font-normal"><select className={cn(PICK, "pe-10", className)} {...rest}>{children}</select><ChevronDown className="pointer-events-none absolute inset-y-0 end-3 my-auto size-4 text-muted-foreground" aria-hidden /></span>
  );
}

export const STEP = "grid size-12 shrink-0 place-items-center rounded-lg border border-input bg-card hover:bg-background disabled:opacity-40 md:size-10";

/** Were these goods in the count the branch made after they were sent? Only a person there knows. */
export function InCount({ at, answer, onAnswer }: { at: string; answer: boolean | undefined; onAnswer: (yes: boolean) => void }) {
  const { t, tf, when } = useWords();
  return (
    <div className="grid gap-2 text-[14px] leading-relaxed text-warning-ink">
      <p>{tf("الصنف ده اتجرد هنا {when}، بعد ما اتبعت. العد كان فيه البضاعة دي؟", { when: when(at) })}</p>
      <div className="flex gap-2">{([[true, "أيوه، اتعدّت"], [false, "لأ"]] as const).map(([yes, label]) => (
        <button key={label} type="button" aria-pressed={answer === yes} onClick={() => onAnswer(yes)} className={cn(buttonVariants({ variant: answer === yes ? "default" : "outline" }), "h-11 px-4 text-sm md:h-10", answer !== yes && "text-foreground")}>{t(label)}</button>
      ))}</div>
    </div>
  );
}

export const Alert = ({ children }: { children: ReactNode }) => (
  <p role="status" className="rounded-lg border border-warning/40 bg-warning/10 px-4 py-3 text-[14px] leading-relaxed text-warning-ink">{children}</p>
);
