import { useId, useState } from "react";
import { Input } from "@/components/kit/input";
import { t } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { callableNumber, type PhoneRule } from "@app/lib/phone";

/** The customer's number, checked while it is typed: letters at once, a number with a digit missing when the box is left.
 * One that only looks wrong is said and kept. */
export function PhoneInput({ value, rule, onChange }: { value: string; rule: PhoneRule | null; onChange: (typed: string) => void }) {
  const id = useId();
  const lang = useUILang();
  const [left, setLeft] = useState(false);
  const phone = rule && callableNumber(value, rule);
  const wrong = !!rule && value.trim() !== "" && !phone && (left || /[^\d٠-٩۰-۹\s().+-]/.test(value));
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <label htmlFor={id}>{t("رقم التليفون")}</label>
      <Input id={id} dir="ltr" inputMode="tel" autoComplete="off" className="pointer-coarse:h-11" value={value} onChange={(e) => onChange(e.target.value)}
        onBlur={() => setLeft(true)} aria-invalid={wrong} aria-describedby={wrong || phone?.landline ? `${id}-says` : undefined} />
      {wrong ? (
        <span id={`${id}-says`} role="alert" className="text-xs text-destructive-ink">
          {rule.wrong[lang]}
        </span>
      ) : phone?.odd ? (
        <span id={`${id}-says`} role="status" className="text-xs text-warning-ink">{t("الرقم ده شكله موبايل مكتوب غلط. راجعه، ولو أرضي كمّل عادي.")}</span>
      ) : phone?.landline && (
        <span id={`${id}-says`} className="text-xs text-muted-foreground">{t("ده رقم أرضي، فمش هينفع تبعتله على واتساب.")}</span>
      )}
    </div>
  );
}

export function NameInput({ value, onChange }: { value: string; onChange: (typed: string) => void }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <label htmlFor={id}>{t("اسم العميل")}</label>
      <Input id={id} autoComplete="off" maxLength={128} className="pointer-coarse:h-11" value={value} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}
