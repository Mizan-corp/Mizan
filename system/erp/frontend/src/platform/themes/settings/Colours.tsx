import { useId, useState } from "react";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import type { SettingsViewProps } from "@app/framework/settings/types";
import { useErpText } from "@app/lib/erpStrings";
import { type Theme, useThemes } from "../data";
import "./strings";

// The ones to see first; the rest open with a tap.
const FIRST = ["mizan", "amber", "cobalt", "emerald", "slate", "indigo", "rose", "teal"];

/** The colours to choose from, each drawn as a small screen that wears them. */
export default function Colours({ setting, values, set }: SettingsViewProps) {
  const { t, tf, named } = useErpText();
  const group = useId();
  const themes = useThemes();
  const [all, setAll] = useState(false);

  if (themes.isPending) return <div className={GRID} role="status" aria-label={t("جاري التحميل")}>{FIRST.map((id) => <Skeleton key={id} className="h-[4.75rem] rounded-lg" />)}</div>;
  if (themes.isError) return (
    <p role="alert" className="text-sm">{t("الألوان ماتحمّلتش.")} <Button variant="link" className="h-11 px-1 underline md:h-9" onClick={() => void themes.refetch()}>{t("جرّب تاني")}</Button></p>
  );
  // What isn't Mizan's was made for this shop or put in by it, so it stands with the first; and what it wears is always in sight.
  const { items, current } = themes.data;
  const place = (x: Theme) => (FIRST.includes(x.id) ? FIRST.indexOf(x.id) : x.source === "mizan" ? 99 : 1);
  const sorted = [...items].sort((a, b) => place(a) - place(b));
  const first = sorted.slice(0, FIRST.length);
  if (!first.some((x) => x.id === current)) first.splice(-1, 1, ...sorted.filter((x) => x.id === current));
  const shown = all ? sorted : first, more = sorted.length - shown.length;
  return (
    <div>
      <div className={GRID}>
        {shown.map((x) => (
          <label key={x.id} className="group relative block cursor-pointer text-center text-[13px]">
            <input type="radio" name={group} value={x.id} checked={values[setting!.name] === x.id} onChange={() => set(setting!.name, x.id)} className="peer absolute inset-0 size-full cursor-pointer opacity-0" />
            <span aria-hidden className="relative mb-1 block h-13 overflow-hidden rounded-lg border border-[color-mix(in_srgb,var(--foreground)_50%,var(--card))] outline-offset-2 group-has-checked:outline-2 group-has-checked:outline-primary group-has-focus-visible:outline-3 group-has-focus-visible:outline-offset-3 group-has-focus-visible:outline-ring"
              style={{ background: x.colours.background ?? undefined }}>
              <span className="absolute inset-y-0 start-0 w-[34%] border-e border-black/10" style={{ background: x.colours.sidebar ?? undefined }} />
              <span className="absolute end-2.5 bottom-2.5 h-3 w-2/5 rounded-sm" style={{ background: x.colours.primary ?? undefined }} />
            </span>
            <span className="block leading-snug peer-checked:font-semibold peer-checked:text-primary">{named(x.name, x.name_en)}</span>
            {x.source === "package" && x.developer && <span className="block text-muted-foreground">{tf("من {who}", { who: x.developer })}</span>}
          </label>
        ))}
      </div>
      {more > 0 && <Button variant="link" className="mt-1.5 h-11 px-0 underline md:h-9" onClick={() => setAll(true)}>{tf("باقي الألوان ({n})", { n: more })}</Button>}
    </div>
  );
}
const GRID = "grid grid-cols-4 gap-x-2.5 gap-y-3 sm:gap-x-3";
