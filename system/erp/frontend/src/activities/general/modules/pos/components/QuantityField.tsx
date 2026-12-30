import { useEffect, useRef, useState } from "react";
import { useToast } from "@/components/ui";
import { sound } from "@/lib/sound";
import { TwoReadings } from "@app/components/TwoReadings";
import { useErpText } from "@app/lib/erpStrings";
import { unitName } from "@app/lib/unitName";
import { readQty } from "../lib";
import "../posStrings";

export const quantityFieldId = (productId: string) => `qty-${productId}`;

/** A cart line's quantity, typed: Enter keeps it and goes back to the scan box, Escape undoes it. One that can't be sold
 * stays as it was typed, or, when it reads two ways, with both to choose from; the sale waits for it. */
export function QuantityField({ id, name, unit, value, fractions, className, onSet, onDone }: {
  id: string; name: string; unit: string; value: string; fractions: boolean; className?: string; onSet: (qty: string) => void; onDone: () => void;
}) {
  const { t, tf, en } = useErpText(), said = unitName(unit, en, 1);
  const { toast } = useToast();
  const [draft, setDraft] = useState<string | null>(null);
  const [wrong, setWrong] = useState<"refused" | "asks" | null>(null);
  const undone = useRef(false);

  function type(text: string | null) {
    setDraft(text);
    setWrong(null);
  }

  // Pressed or scanned to another quantity since: that one is on the line.
  useEffect(() => { if (wrong) type(null); }, [value]);

  /** Whether the field may be left: a wrong quantity says why. */
  function keep(): boolean {
    if (draft === null || draft.trim() === value) return true;
    const read = readQty(draft, fractions);
    if ("qty" in read) {
      onSet(read.qty);
      return true;
    }
    sound.error();
    setWrong(read.issue === "two" ? "asks" : "refused");
    if (read.issue !== "two") toast("warning", read.issue === "whole"
      ? tf("«{name}» يُباع بالعدد الصحيح (وحدته «{unit}»)", { name, unit: said })
      : t("اكتب كمية أكبر من صفر، بثلاث خانات عشرية على الأكثر"));
    return false;
  }

  return (
    <>
      <input
        id={quantityFieldId(id)}
        data-cart-number="true"
        inputMode={fractions ? "decimal" : "numeric"}
        autoComplete="off"
        aria-label={tf("كمية {name}", { name })}
        aria-invalid={!!wrong || undefined}
        className={className ?? "num h-7.5 w-13 rounded border border-line bg-background text-center font-mono text-xs font-bold focus:border-primary focus:outline-none aria-invalid:border-destructive pointer-coarse:h-11 pointer-coarse:w-16 pointer-coarse:text-base"}
        value={draft ?? value}
        onFocus={(e) => { undone.current = false; e.target.select(); }}
        onChange={(e) => type(e.target.value)}
        onBlur={() => { if (undone.current || keep()) type(null); }}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            if (!keep()) { e.currentTarget.select(); return; }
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
      {wrong === "asks" && (
        <TwoReadings typed={draft ?? ""} unit={unitName(unit, en)} className="order-last w-0 min-w-full basis-full flex-col items-stretch p-1"
          onPick={(qty) => { undone.current = true; onSet(qty); type(null); onDone(); }} />
      )}
    </>
  );
}
