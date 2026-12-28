import { cn } from "@/lib/utils";
import { QtyUnit } from "@app/components/QtyUnit";
import { useErpText } from "@app/lib/erpStrings";
import { twoReadings } from "@app/lib/quantity";
import "@app/lib/quantityStrings";

/** Under a quantity box holding «1,500»: «1.5 كجم» or «1500 كجم», to tap instead of typing it again. */
export function TwoReadings({ typed, unit, onPick, className }: {
  typed: string; unit: string; onPick: (qty: string) => void; className?: string;
}) {
  const { t } = useErpText();
  const two = twoReadings(typed);
  if (!two) return null;
  return (
    <div className={cn("flex flex-wrap items-center gap-1.5", className)}>
      <p role="alert" className="text-xs font-medium text-destructive-ink">{t("تقصد كام؟")}</p>
      {two.map((qty) => (
        // Pressing it doesn't leave the box first: the box is what it answers.
        <button key={qty} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => onPick(qty)}
          className="h-8 grow whitespace-nowrap rounded-md border border-primary/50 bg-background px-2.5 text-xs font-bold text-foreground hover:bg-primary/10 pointer-coarse:h-11 pointer-coarse:text-sm">
          <QtyUnit qty={qty} unit={unit} />
        </button>
      ))}
    </div>
  );
}
