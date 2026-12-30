import { useRef, useState } from "react";
import { sound } from "@/lib/sound";
import { useErpText } from "@app/lib/erpStrings";
import { readMoney, UNREAD } from "../money";
import { Under, wrong } from "./Under";

const PRICE_FIELD = "pos-line-price";

/** A cart line's own price. One that can't be read stays as it was typed, and the sale waits for it; an empty box
 * is the product's price again, and Escape leaves the line as it was. */
export function PriceField({ name, value, onPrice, onClose, className }: {
  name: string; value: string; onPrice: (price: string | undefined) => void; onClose: () => void;
  /** The new till's box, which starts with the price selected. */
  className?: string;
}) {
  const { tf } = useErpText();
  const [text, setText] = useState(value);
  const [left, setLeft] = useState(false);
  const closing = useRef(false);
  const { amount, unread } = readMoney(text);
  const issue = left && unread ? UNREAD : null;

  function keep() {
    if (closing.current) return;
    if (unread) { setLeft(true); sound.error(); return; }
    closing.current = true;
    if (text !== value) onPrice(amount?.toString());
    onClose();
  }
  return (
    <span className="inline-flex flex-col" onClick={(e) => e.stopPropagation()}>
      <input
        autoFocus
        {...wrong(PRICE_FIELD, issue)}
        data-cart-number="true"
        onFocus={(e) => className && e.target.select()}
        className={`num ${className ?? "w-20 rounded border bg-background px-1 py-0.5 text-[11px] font-bold text-foreground pointer-coarse:h-11"} ${issue ? "border-destructive" : "border-primary/50"}`}
        inputMode="decimal"
        autoComplete="off"
        aria-label={tf("سعر {name}", { name })}
        value={text}
        onChange={(e) => { setText(e.target.value); setLeft(false); }}
        onKeyDown={(e) => {
          if (e.key === "Enter") { e.preventDefault(); keep(); }
          if (e.key === "Escape") { e.stopPropagation(); closing.current = true; onClose(); }
        }}
        onBlur={keep}
      />
      <Under of={PRICE_FIELD} text={issue} className="max-w-48 whitespace-normal font-sans" />
    </span>
  );
}
