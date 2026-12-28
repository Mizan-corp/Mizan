import { useRef, useState } from "react";
import { useToast } from "@/components/ui";
import { sound } from "@/lib/sound";
import { useErpText } from "@app/lib/erpStrings";
import { readQty } from "../lib";
import "../posStrings";

export const quantityFieldId = (productId: string) => `qty-${productId}`;

/** A cart line's quantity, typed: Enter keeps it and goes back to the scan box, Escape undoes it. */
export function QuantityField({ id, name, unit, value, fractions, onSet, onDone }: {
  id: string; name: string; unit: string; value: string; fractions: boolean; onSet: (qty: string) => void; onDone: () => void;
}) {
  const { t, tf } = useErpText();
  const { toast } = useToast();
  const [draft, setDraft] = useState<string | null>(null);
  const undone = useRef(false);

  /** Whether the field may be left: a wrong quantity says why, and the one before stays. */
  function keep(): boolean {
    if (draft === null || draft.trim() === value) return true;
    const read = readQty(draft, fractions);
    if ("qty" in read) {
      onSet(read.qty);
      return true;
    }
    sound.error();
    toast("warning", read.issue === "whole"
      ? tf("«{name}» يُباع بالعدد الصحيح (وحدته «{unit}»)", { name, unit })
      : t("اكتب كمية أكبر من صفر، بثلاث خانات عشرية على الأكثر"));
    return false;
  }

  return (
    <input
      id={quantityFieldId(id)}
      data-quantity-input="true"
      inputMode={fractions ? "decimal" : "numeric"}
      autoComplete="off"
      aria-label={tf("كمية {name}", { name })}
      className="num h-7.5 w-13 rounded border border-line bg-background text-center font-mono text-xs font-bold focus:border-primary focus:outline-none pointer-coarse:h-11 pointer-coarse:w-16 pointer-coarse:text-base"
      value={draft ?? value}
      onFocus={(e) => { undone.current = false; e.target.select(); }}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={() => { if (!undone.current) keep(); setDraft(null); }}
      onKeyDown={(e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          if (!keep()) { e.currentTarget.select(); return; }
          undone.current = true; // kept already: leaving the field must not do it again
          setDraft(null);
          onDone();
        } else if (e.key === "Escape") {
          e.stopPropagation();
          undone.current = true;
          setDraft(null);
          onDone();
        }
      }}
    />
  );
}
