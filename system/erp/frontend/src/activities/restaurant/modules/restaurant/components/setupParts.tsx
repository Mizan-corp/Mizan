import { type ReactNode, useId } from "react";
import { ArrowRight, Minus, Plus } from "lucide-react";
import { Button, Input } from "@/components/ui";
import { cn } from "@/lib/utils";
import { D, money, qty, readAmount } from "@/lib/format";
import { type CountForms, countForm } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { DISH_WORDS } from "../restaurantStrings";

/** «45», «45.50»: the pound is not said beside every dish. */
export const plain = (v: string | number): string => (D(v).isInteger() ? qty(v) : money(v));

const DISHES: CountForms = ["صنف واحد", "صنفين", "{n} أصناف", "{n} صنف"];
const SIZES: CountForms = ["حجم واحد", "حجمين", "{n} أحجام", "{n} حجم"];
const TABLES: CountForms = ["ترابيزة واحدة", "ترابيزتين", "{n} ترابيزات", "{n} ترابيزة"];
const CHAIRS: CountForms = ["كرسي", "كرسيين", "{n} كراسي", "{n} كرسي"];

/** «3 أصناف», "3 dishes". */
export function useCounts() {
  const { tf } = useErpText(DISH_WORDS);
  const say = (forms: CountForms) => (n: number) => tf(forms[countForm(n)], { n });
  return { dishes: say(DISHES), sizes: say(SIZES), tables: say(TABLES), chairs: say(CHAIRS) };
}

/** What a page's panel tells the page: whether it holds something not saved, and that it is done. */
export interface PanelProps { onDirty: (dirty: boolean) => void; onClose: () => void }

/** Beside the list on a wide screen; in its place, with a way back, on a phone. */
export function Panel({ title, sub, children, foot, onBack, onSubmit }: {
  title: string; sub?: ReactNode; children: ReactNode; foot?: ReactNode; onBack: () => void; onSubmit?: () => void;
}) {
  const { t } = useErpText();
  return (
    <form aria-label={title} onSubmit={(e) => { e.preventDefault(); onSubmit?.(); }}
          className="flex min-h-0 flex-col rounded-xl border border-border bg-card lg:sticky lg:top-4 lg:max-h-[calc(100dvh-7rem)]">
      <header className="flex items-center gap-1 border-b border-border p-2 lg:p-4">
        <Button variant="ghost" type="button" className="size-11 px-0! lg:hidden" aria-label={t("ارجع")} onClick={onBack}><ArrowRight className="size-5 ltr:rotate-180" /></Button>
        <div className="min-w-0">
          <h2 className="truncate text-lg font-semibold"><bdi>{title}</bdi></h2>
          {sub && <p className="text-sm text-muted-foreground">{sub}</p>}
        </div>
      </header>
      <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto p-4">{children}</div>
      {foot && <footer className="flex flex-col gap-3 border-t border-border p-4 max-lg:sticky max-lg:bottom-0 max-lg:rounded-b-xl max-lg:bg-card">{foot}</footer>}
    </form>
  );
}

/** What the side says before anything is picked. A phone has no side. */
export function Idle({ children }: { children: ReactNode }) {
  return <p className="rounded-xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground max-lg:hidden">{children}</p>;
}

export function Labelled({ label, children }: { label: string; children: (id: string) => ReactNode }) {
  const id = useId();
  return <div className="flex min-w-0 flex-1 flex-col gap-1.5"><label htmlFor={id} className="text-sm font-medium">{label}</label>{children(id)}</div>;
}

export function TextField({ label, value, onChange, ...rest }: { label: string; value: string; onChange: (v: string) => void } & Omit<React.ComponentProps<typeof Input>, "value" | "onChange">) {
  return <Labelled label={label}>{(id) => <Input id={id} dir="auto" className="h-11" value={value} onChange={(e) => onChange(e.target.value)} {...rest} />}</Labelled>;
}

/** A small whole number, changed by pressing; the `big` one can be written too. */
export function Stepper({ value, onChange, min, max, less, more, label, big }: {
  value: number; onChange: (n: number) => void; min: number; max: number; less: string; more: string; label: string; big?: boolean;
}) {
  const side = cn("grid place-items-center text-primary disabled:text-muted-foreground/40", big ? "size-14" : "size-11");
  return (
    <div role="group" aria-label={label} className="flex w-fit items-center rounded-lg border border-input bg-card">
      <button type="button" className={side} aria-label={less} disabled={value <= min} onClick={() => onChange(value - 1)}><Minus className="size-5" /></button>
      {big ? (
        <input aria-label={label} inputMode="numeric" className="num h-14 w-16 bg-transparent text-center text-2xl font-bold outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40"
               value={value} onFocus={(e) => e.target.select()} onChange={(e) => { const n = readAmount(e.target.value, 0); if (n) onChange(Math.min(max, Math.max(min, n.toNumber()))); }} />
      ) : <output className="num min-w-9 text-center text-base font-semibold">{value}</output>}
      <button type="button" className={side} aria-label={more} disabled={value >= max} onClick={() => onChange(value + 1)}><Plus className="size-5" /></button>
    </div>
  );
}

export function Tick({ checked, disabled, onChange, title, note }: { checked: boolean; disabled?: boolean; onChange: (on: boolean) => void; title: string; note?: string }) {
  return (
    <label className="flex min-h-12 cursor-pointer items-center gap-3 border-t border-border/60 py-1.5 first:border-t-0 has-disabled:cursor-default">
      <input type="checkbox" className="size-5 shrink-0 accent-primary" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span className="min-w-0"><span className="block font-medium"><bdi>{title}</bdi></span>{note && <span className="block text-sm text-muted-foreground">{note}</span>}</span>
    </label>
  );
}
