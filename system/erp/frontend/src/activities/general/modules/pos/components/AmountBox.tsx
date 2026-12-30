import { type InputHTMLAttributes, useRef, useState } from "react";

import { Input } from "@/components/ui";
import { useHasKeys } from "@/lib/keyboard";
import { amountTyped } from "../money";

/** An amount, typed. `value` and `onType` have it as the server reads it; the box shows it as it was typed.
 * A scan with the cursor here is still a scan: the till's reader takes its digits back out (`data-cart-number`), and
 * its Enter confirms nothing. Nor does anyone else's, unless it `submits` its form.
 * On a touch screen it is typed into with a `WithKeypad` around it. */
export function AmountBox({ value, onType, submits = false, ...props }: { value: string; onType: (v: string) => void; submits?: boolean } & Omit<InputHTMLAttributes<HTMLInputElement>, "value">) {
  const keys = useHasKeys();
  const [text, setText] = useState(value);
  const was = useRef(value);
  return (
    <Input {...props} data-cart-number="typed" inputMode={keys ? "decimal" : "none"} autoComplete="off" dir="ltr" value={amountTyped(text)?.value === value ? text : value}
      onFocus={(e) => { was.current = value; e.target.select(); }}
      onChange={(e) => {
        const typed = amountTyped(e.target.value);
        if (!typed) return;
        setText(typed.text);
        onType(typed.value);
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") { if (!submits) e.preventDefault(); was.current = value; }
        if (e.key === "Escape") { e.stopPropagation(); onType(was.current); }
      }} />
  );
}
