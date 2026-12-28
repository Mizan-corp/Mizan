import { Search, X } from "lucide-react";
import type { KeyboardEvent, Ref } from "react";
import { cn } from "@/lib/utils";
import { useErpText } from "@app/lib/erpStrings";

/** The settings' one search box: the large one on their first page, the list's on every other. The room for
 * its icon is on the app's side, not the text's: an empty field is always left to right. */
export function FindBox({ value, onChange, onKeyDown, large, hint, ref }: {
  value: string; onChange: (text: string) => void; onKeyDown?: (e: KeyboardEvent<HTMLInputElement>) => void; large?: boolean; hint?: string; ref?: Ref<HTMLInputElement>;
}) {
  const { t, en } = useErpText();
  return (
    <div role="search" className="relative">
      <Search className={cn("pointer-events-none absolute top-1/2 -translate-y-1/2 text-muted-foreground", large ? "start-4 size-5" : "start-3 size-4")} aria-hidden />
      <input ref={ref} type="text" enterKeyHint="search" autoComplete="off" spellCheck={false} dir="auto" aria-label={t("دوّر في الإعدادات")}
        placeholder={hint ?? t("دوّر في الإعدادات")}
        value={value} onChange={(e) => onChange(e.target.value)} onKeyDown={onKeyDown}
        className={cn("w-full rounded-lg border border-[color-mix(in_srgb,var(--foreground)_50%,var(--card))] bg-card text-foreground outline-none placeholder:text-muted-foreground",
          "focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50", en ? "text-left" : "text-right", large ? cn("h-13 text-base", en ? "pl-12" : "pr-12", value ? (en ? "pr-12" : "pl-12") : en ? "pr-3" : "pl-3") : cn("h-10 text-sm", en ? "pr-3 pl-9" : "pr-9 pl-3"))} />
      {large && value && (
        <button type="button" onClick={() => onChange("")} aria-label={t("امسح")}
          className="absolute end-1 top-1/2 grid size-11 -translate-y-1/2 place-items-center rounded-lg text-muted-foreground transition hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
          <X className="size-4" aria-hidden />
        </button>
      )}
    </div>
  );
}
