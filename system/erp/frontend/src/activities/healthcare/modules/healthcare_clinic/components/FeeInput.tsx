import { Input } from "@/components/kit/input";
import { labelClass } from "./formStyles";

// A price the clinic types: never filled in for it, and 0 is a free service.
export default function FeeInput({ id, label, hint, value, onChange }: {
  id: string;
  label: string;
  hint: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <div>
      <label htmlFor={id} className={labelClass}>{label}</label>
      <Input id={id} type="number" required min={0} step="0.01" inputMode="decimal" value={value} aria-describedby={`${id}-hint`}
        onChange={(e) => onChange(e.target.value)} className="h-9 text-xs num" />
      <p id={`${id}-hint`} className="text-xs text-muted-foreground mt-1">{hint}</p>
    </div>
  );
}
