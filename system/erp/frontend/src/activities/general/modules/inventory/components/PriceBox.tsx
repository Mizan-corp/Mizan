import { Input } from "@/components/ui";
import { parseNumber } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import "../inventoryStrings";

/** A price typed by hand, in Arabic or English digits: it says so when it can't be read, else `note`. */
export function PriceBox({ id, value, onChange, note, placeholder }: {
  id: string; value: string; onChange: (v: string) => void; note?: string | null; placeholder?: string;
}) {
  const { t } = useErpText();
  const bad = !!value.trim() && !parseNumber(value, 2);
  return (
    <div className="flex flex-col gap-1">
      <Input id={id} className="num" inputMode="decimal" value={value} placeholder={placeholder} aria-invalid={bad || undefined}
             onChange={(e) => onChange(e.target.value)} />
      {bad ? <p role="alert" className="text-xs text-destructive-ink">{t("اكتب السعر بالأرقام، زي 33.50.")}</p>
        : note ? <p role="status" className="text-xs text-muted-foreground">{note}</p> : null}
    </div>
  );
}
