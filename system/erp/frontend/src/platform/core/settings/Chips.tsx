import { Check } from "lucide-react";
import { cn } from "@/lib/utils";
import { EDGE } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";

/** Several of a few, each on or off with a tap. */
export function Chips({ options, value, onChange, disabled }: {
  options: { id: string; name: string; disabled?: boolean }[]; value: string[]; onChange: (ids: string[]) => void; disabled?: boolean;
}) {
  const { lang } = useErpText();
  return (
    <div className="flex flex-wrap content-start gap-2">
      {options.map((o) => {
        const on = value.includes(o.id), off = disabled || o.disabled;
        return (
          <label key={o.id} className={cn("relative flex min-h-11 max-w-full items-center gap-2 rounded-lg border px-3.5 py-1.5 text-sm transition-colors has-focus-visible:ring-3 has-focus-visible:ring-ring/50 md:min-h-10",
            off ? "opacity-60" : "cursor-pointer", on ? "border-primary bg-secondary/50 font-medium text-primary ring-1 ring-primary" : cn(EDGE, !off && "hover:bg-secondary/50"))}>
            <input type="checkbox" checked={on} disabled={off} onChange={(e) => onChange(e.target.checked ? [...value, o.id] : value.filter((x) => x !== o.id))} className="absolute inset-0 cursor-[inherit] opacity-0" />
            {on && <Check className="size-4 shrink-0" aria-hidden />}
            <span className="min-w-0 break-words" lang={lang(o.name)}>{o.name}</span>
          </label>
        );
      })}
    </div>
  );
}
