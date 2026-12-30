import { Delete } from "lucide-react";
import { type ReactNode, type RefObject, useRef, useState } from "react";

import { useHasKeys } from "@/lib/keyboard";
import { useErpText } from "@app/lib/erpStrings";
import "../payStrings";

const DIGITS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0"];
export const isNumberBox = (el: Element | null): el is HTMLInputElement => el instanceof HTMLInputElement && el.dataset.cartNumber !== undefined;

/** Digits for a touch screen, typed into the number box that has the cursor, or `to`; or given to `onKey` ("" takes the
 * last one back). A phone's own keyboard would cover the button that confirms, so the boxes ask for none (`inputMode="none"`). */
export function Keypad({ to, onKey, off = false }: { to?: RefObject<HTMLInputElement | null>; onKey?: (key: string) => void; off?: boolean }) {
  const { t } = useErpText();
  const press = (key: string) => {
    if (onKey) return onKey(key);
    const box = isNumberBox(document.activeElement) ? document.activeElement : to?.current;
    if (!box?.isConnected) return;
    box.focus();
    const from = box.selectionStart ?? box.value.length, end = box.selectionEnd ?? from;
    box.setRangeText(key, key || from !== end ? from : Math.max(0, from - 1), end, "end");
    box.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const button = (key: string, face: ReactNode, name?: string) => (
    // The cursor stays where it is.
    <button key={key} type="button" aria-label={name} onPointerDown={(e) => e.preventDefault()} onMouseDown={(e) => e.preventDefault()} onClick={() => press(key)}
      className="num grid h-[clamp(2.75rem,7svh,3.5rem)] place-items-center rounded-xl border border-line bg-card text-2xl font-bold active:bg-secondary">{face}</button>
  );
  return <div dir="ltr" inert={off} className={`grid grid-cols-3 gap-2 ${off ? "opacity-40" : ""}`}>{DIGITS.map((d) => button(d, d))}{button("", <Delete className="size-6" aria-hidden />, t("امسح آخر رقم"))}</div>;
}

/** On a touch screen, the keypad comes under the number box inside once that is pressed. */
export function WithKeypad({ children }: { children: ReactNode }) {
  const keys = useHasKeys();
  const [typing, setTyping] = useState(false);
  const box = useRef<HTMLInputElement>(null);
  return <div className="contents" onFocus={(e) => { if (isNumberBox(e.target)) { box.current = e.target; setTyping(true); } }}>{children}{!keys && typing && <Keypad to={box} />}</div>;
}
