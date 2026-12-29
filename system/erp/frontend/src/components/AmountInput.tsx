import type { ComponentProps, ReactNode } from "react";
import { Input } from "@/components/ui";
import { cn } from "@/lib/utils";
import { amountProblem, type AmountRule } from "@app/lib/amount";
import { useErpText } from "@app/lib/erpStrings";
import "@app/lib/amountStrings";

/** Every box an amount is typed in. It keeps what was typed and says under it when it can't be read; the form reads
 * it with `readAmount` (@/lib/format), never by itself. In a table, `quiet` leaves the words to the form's own list. */
export function AmountInput({ value, onChange, places, minus, positive, min, max, note, quiet, className, ...rest }:
  Omit<ComponentProps<typeof Input>, "value" | "onChange" | "inputMode" | "type" | "min" | "max"> & AmountRule & {
    value: string; onChange: (typed: string) => void; note?: ReactNode; quiet?: boolean;
  }) {
  const { tf } = useErpText();
  const problem = amountProblem(value, { places, minus, positive, min, max });
  const input = (
    <Input {...rest} className={cn("num max-md:h-11", className)} inputMode={minus ? "text" : places === 0 ? "numeric" : "decimal"} value={value}
           aria-invalid={!!problem || rest["aria-invalid"] || undefined} onChange={(e) => onChange(e.target.value)} />
  );
  if (quiet) return input;
  return (
    <div className="flex flex-col gap-1">
      {input}
      {problem ? <p role="alert" className="text-xs text-destructive-ink">{tf(problem, { min: min ?? 0, max: max ?? 0 })}</p>
        : note ? <p role="status" className="text-xs text-muted-foreground">{note}</p> : null}
    </div>
  );
}

/** Why the button under it is off: what is still to be written or put right. Nothing when nothing is. */
export function StillNeeded({ items }: { items: (string | false | null | undefined)[] }) {
  const { t, tf } = useErpText();
  const what = items.filter((i): i is string => !!i);
  if (!what.length) return null;
  return <p className="text-xs text-muted-foreground">{tf("عشان تكمّل: {what}", { what: what.map((w) => t(w)).join(t("، ")) })}</p>;
}
