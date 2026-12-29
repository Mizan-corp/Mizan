import { useRef, useState } from "react";
import { useToast } from "@/components/ui";
import { sound } from "@/lib/sound";
import { TwoReadings } from "@app/components/TwoReadings";
import { useErpText } from "@app/lib/erpStrings";
import { readQty } from "../lib";
import "../posStrings";

export const quantityFieldId = (productId: string) => `qty-${productId}`;

/** A cart line's quantity, typed: Enter keeps it and goes back to the scan box, Escape undoes it. One that reads two ways
 * stays, with both to choose from, and the sale waits for the answer. */
export function QuantityField({ id, name, unit, value, fractions, onSet, onDone }: {
  id: string; name: string; unit: string; value: string; fractions: boolean; onSet: (qty: string) => void; onDone: () => void;
}) {
  const { t, tf } = useErpText();
  const { toast } = useToast();
  const [draft, setDraft] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const undone = useRef(false);

  function type(text: string | null) {
    setDraft(text);
    setAsking(false);
  }

  /** Whether the field may be left: a wrong quantity says why, and the one before stays. */
  function keep(): "kept" | "refused" | "asks" {
    if (draft === null || draft.trim() === value) return "kept";
    const read = readQty(draft, fractions);
    if ("qty" in read) {
      onSet(read.qty);
      return "kept";
    }
    sound.error();
    if (read.issue === "two") {
      setAsking(true);
      return "asks";
    }
    toast("warning", read.issue === "whole"
      ? tf("«{name}» يُباع بالعدد الصحيح (وحدته «{unit}»)", { name, unit })
      : t("اكتب كمية أكبر من صفر، بثلاث خانات عشرية على الأكثر"));
    return "refused";
  }

  return (
    <>
      <input
        id={quantityFieldId(id)}
        data-cart-number="true"
        inputMode={fractions ? "decimal" : "numeric"}
        autoComplete="off"
        aria-label={tf("كمية {name}", { name })}
        aria-invalid={asking || undefined}
        className="num h-7.5 w-13 rounded border border-line bg-background text-center font-mono text-xs font-bold focus:border-primary focus:outline-none aria-invalid:border-destructive pointer-coarse:h-11 pointer-coarse:w-16 pointer-coarse:text-base"
        value={draft ?? value}
        onFocus={(e) => { undone.current = false; e.target.select(); }}
        onChange={(e) => type(e.target.value)}
        onBlur={() => { if (undone.current || keep() !== "asks") type(null); }}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            if (keep() !== "kept") { e.currentTarget.select(); return; }
            undone.current = true; // kept already: leaving the field must not do it again
            type(null);
            onDone();
          } else if (e.key === "Escape") {
            e.stopPropagation();
            undone.current = true;
            type(null);
            onDone();
          }
        }}
      />
      {asking && (
        <TwoReadings typed={draft ?? ""} unit={unit} className="order-last w-0 min-w-full basis-full flex-col items-stretch p-1"
          onPick={(qty) => { undone.current = true; onSet(qty); type(null); onDone(); }} />
      )}
    </>
  );
}
