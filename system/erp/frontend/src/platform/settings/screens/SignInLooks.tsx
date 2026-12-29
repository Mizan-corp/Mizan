// «شكل شاشة الدخول»: the sign-in page's three looks, each drawn small by the page's own component.
// It only shows and picks; loading and saving are the screen's around it.
import { useId } from "react";
import { useErpText } from "@app/lib/erpStrings";
import { LOOKS, type Look } from "@app/platform/core/components/signin/looks";
import type { Person } from "@app/platform/core/components/signin/people";
import type { SignInShop } from "@app/platform/core/components/signin/SignInFrame";
import { SignInPreview } from "@app/platform/core/components/signin/SignInPreview";
import "./settingsStrings";

const LOOK_WORDS: Record<Look, { name: string; about: string }> = {
  people: { name: "اختار اسمك", about: "كل واحد يدوس على اسمه ويكتب كلمة السر. مناسب لجهاز بيشتغل عليه كذا حد." },
  big_name: { name: "اسم المحل كبير", about: "اسم المحل مالي الصفحة، وجنبه خانات الدخول." },
  card: { name: "كارت على لون أو صورة", about: "خانات الدخول في كارت، ووراه صورة المحل أو لونه." },
};

export function SignInLooks({ value, onChange, shop, people }: { value: Look; onChange: (look: Look) => void; shop: SignInShop; people: Person[] }) {
  const { t } = useErpText();
  const base = useId();
  return (
    <fieldset className="space-y-3">
      <legend className="text-base font-semibold text-foreground">{t("شكل شاشة الدخول")}</legend>
      <div className="grid gap-4 sm:grid-cols-3">
        {LOOKS.map((id) => (
          <label key={id} htmlFor={`${base}-look-${id}`} className={`block cursor-pointer overflow-hidden rounded-2xl border bg-card has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring ${value === id ? "border-primary ring-1 ring-primary" : "border-border hover:border-primary/50"}`}>
            <SignInPreview look={id} shop={shop} people={people} />
            <span className="flex items-start gap-3 border-t border-border p-4">
              <input id={`${base}-look-${id}`} type="radio" name={`${base}-look`} value={id} checked={value === id} onChange={() => onChange(id)} aria-describedby={`${base}-${id}`} className="mt-1 size-4 shrink-0 accent-primary" />
              <span>
                <span className="block text-sm font-semibold text-foreground">{t(LOOK_WORDS[id].name)}</span>
                <span id={`${base}-${id}`} className="mt-0.5 block text-[13px] text-muted-foreground">{t(LOOK_WORDS[id].about)}</span>
              </span>
            </span>
          </label>
        ))}
      </div>
      {value === "people" && <p className="text-[13px] text-muted-foreground">{t("الاسم بيظهر على الجهاز بعد أول دخول منه. أي جهاز جديد بيبدأ باسم المستخدم وكلمة السر.")}</p>}
    </fieldset>
  );
}
