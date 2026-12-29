import { Input } from "@/components/kit/input";
import { parseNumber } from "@/lib/format";

// A number typed by hand, in Arabic or English digits. Not type="number": the browser drops a comma as it is
// typed there, so 33,5 became 335. What can't be read is said under the box and stops the form.
export default function NumberBox({ id, value, onChange, wrong, max, hint, required, className }: {
  id: string;
  value: string;
  onChange: (value: string) => void;
  wrong: string;
  max?: number;
  hint?: string;
  required?: boolean;
  className?: string;
}) {
  const read = parseNumber(value, 2);
  const bad = !!value.trim() && (!read || (max !== undefined && read.gt(max)));
  return (
    <>
      <Input id={id} inputMode="decimal" required={required} value={value} aria-invalid={bad || undefined}
        aria-describedby={bad || hint ? `${id}-hint` : undefined}
        ref={(el: HTMLInputElement | null) => { el?.setCustomValidity(bad ? wrong : ""); }}
        onChange={(e) => onChange(e.target.value)} className={className} />
      {bad ? <p id={`${id}-hint`} role="alert" className="text-xs text-destructive-ink mt-1">{wrong}</p>
        : hint ? <p id={`${id}-hint`} className="text-xs text-muted-foreground mt-1">{hint}</p> : null}
    </>
  );
}
