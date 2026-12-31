import { Input } from "@/components/ui";
import { cn } from "@/lib/utils";
import { useErpText } from "@app/lib/erpStrings";

/** A reason: one of the usual ones, or what he writes. */
export function Why({ options, value, onChange }: { options: string[]; value: string; onChange: (why: string) => void }) {
  const { t } = useErpText();
  return (
    <div className="flex flex-col gap-2">
      <span id="why" className="font-medium">{t("ليه؟")}</span>
      <div className="grid grid-cols-2 gap-2">
        {options.map((w) => (
          <button key={w} type="button" aria-pressed={value === t(w)} onClick={() => onChange(t(w))}
                  className={cn("min-h-11 rounded-lg border px-3 py-1.5 leading-tight font-medium", value === t(w) ? "border-primary bg-primary/8 text-primary" : "border-input hover:border-primary/50")}>{t(w)}</button>
        ))}
      </div>
      <Input aria-labelledby="why" dir="auto" className="h-11" maxLength={200} value={value} placeholder={t("أو اكتب السبب")} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}
