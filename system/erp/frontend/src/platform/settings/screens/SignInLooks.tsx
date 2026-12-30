// «شكل شاشة الدخول»: the sign-in page's three looks, each drawn small by the page's own component.
import { useId } from "react";
import { cn } from "@/lib/utils";
import { useDeclared } from "@app/framework/settings/data";
import type { SettingsViewProps } from "@app/framework/settings/types";
import { useErpText } from "@app/lib/erpStrings";
import { type Look } from "@app/platform/core/components/signin/looks";
import { SignInPreview } from "@app/platform/core/components/signin/SignInPreview";
import { useSignInPage } from "./signIn";

export default function SignInLooks({ setting, values, set }: SettingsViewProps) {
  const { t } = useErpText();
  const tx = useDeclared();
  const group = useId();
  const page = useSignInPage(values);
  const { name, options } = setting!;
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-3">
        {options!.map((o) => (
          <label key={o.value} className={cn("relative block cursor-pointer overflow-hidden rounded-lg border bg-card has-focus-visible:ring-3 has-focus-visible:ring-ring/50",
            values[name] === o.value ? "border-primary text-primary ring-1 ring-primary" : "border-[color-mix(in_srgb,var(--foreground)_50%,var(--card))]")}>
            <input type="radio" name={group} value={o.value} checked={values[name] === o.value} onChange={() => set(name, o.value)} aria-describedby={`${group}-${o.value}`} className="absolute inset-0 z-1 size-full cursor-pointer opacity-0" />
            <SignInPreview look={o.value as Look} {...page} />
            <span className="block border-t border-border px-3 py-2.5">
              <span className="block font-medium">{tx(o, "label")}</span>
              <span id={`${group}-${o.value}`} className="mt-0.5 block text-[13px] leading-relaxed text-muted-foreground">{tx(o, "help")}</span>
            </span>
          </label>
        ))}
      </div>
      {values[name] === "people" && <p className="text-[13px] leading-relaxed text-muted-foreground">{t("الاسم بيظهر على الجهاز بعد أول دخول منه. أي جهاز جديد بيبدأ باسم المستخدم وكلمة السر.")}</p>}
    </div>
  );
}
