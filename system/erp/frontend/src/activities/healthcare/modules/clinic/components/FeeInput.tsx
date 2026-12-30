import { UNREAD_AMOUNT } from "@app/lib/amount";
import NumberBox from "./NumberBox";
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
      <NumberBox id={id} required value={value} onChange={onChange} hint={hint} wrong={UNREAD_AMOUNT} className="h-9 text-xs num" />
    </div>
  );
}
