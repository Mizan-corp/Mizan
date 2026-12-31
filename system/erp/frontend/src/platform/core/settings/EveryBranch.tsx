import { useId } from "react";
import { cn } from "@/lib/utils";
import { EDGE } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import { HELP } from "./parts";

/** What comes with «كل الفروع» because it is the whole company's, by the permission that opens it. */
const WITH_IT = [["finance", "حسابات الشركة"], ["payroll", "المرتبات"], ["settings", "إعدادات المحل"]] as const;

/** «كل الفروع»: the one choice that makes a branch's manager the shop's. Beside the branches, for who manages something. */
export function EveryBranch({ permissions, checked, disabled, onChange }: { permissions: string[]; checked: boolean; disabled?: boolean; onChange: (every: boolean) => void }) {
  const { t, tf, en } = useErpText();
  const id = useId();
  const more = WITH_IT.filter(([p]) => permissions.includes(p)).map(([, name]) => (en ? t(name).toLowerCase() : name)).join(t("، "));
  return (
    <label className={cn("relative flex min-h-11 items-start gap-3 rounded-lg border px-3.5 py-2.5 text-sm transition-colors has-focus-visible:ring-3 has-focus-visible:ring-ring/50",
      disabled ? "opacity-60" : "cursor-pointer", checked ? "border-primary bg-secondary/50 ring-1 ring-primary" : cn(EDGE, !disabled && "hover:bg-secondary/50"))}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} aria-labelledby={`${id}-name`} aria-describedby={`${id}-says`} className="mt-1 size-4 shrink-0 accent-primary outline-none" />
      <span className="min-w-0">
        <span id={`${id}-name`} className={cn("block font-medium", checked && "text-primary")}>{t("كل الفروع")}</span>
        <span id={`${id}-says`} className={cn("block", HELP)}>{more ? tf("وأي فرع يتفتح بعد كده. ومعاها: {names}.", { names: more }) : t("وأي فرع يتفتح بعد كده.")}</span>
      </span>
    </label>
  );
}
