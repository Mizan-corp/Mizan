import { ChevronLeft, ChevronRight, ExternalLink } from "lucide-react";
import { useId } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/utils";
import { Switch } from "@/components/kit/switch";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { useDeclared, useShown } from "./data";
import type { Setting, SettingValue } from "./types";

// A field's edge has to be seen (3:1, WCAG 1.4.11) in every theme: the usual input border is far lighter.
const EDGE = "border-[color-mix(in_srgb,var(--foreground)_50%,var(--card))]";
const FIELD = cn("w-full rounded-lg border bg-card px-3 text-base text-foreground outline-none placeholder:text-muted-foreground md:text-sm",
  "focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive aria-invalid:ring-1 aria-invalid:ring-destructive", EDGE);
const ROW = "border-t border-border px-4 py-3.5 text-sm leading-relaxed first:border-t-0 sm:px-5";

/** One setting, on one line: its name, what it changes, its control. */
export function SettingRow({ setting, value, onChange, problem, lit }: {
  setting: Setting; value: SettingValue; onChange: (value: SettingValue) => void; problem?: string; lit?: boolean;
}) {
  const id = useId();
  const tx = useDeclared();
  const shown = useShown();
  const label = tx(setting, "label"), help = tx(setting, "help");
  const { type } = setting;
  if (type === "link") return <GoRow to={setting.to!} name={setting.name} label={label} help={help} now={shown(setting, value)} away lit={lit} />;

  const described = [help && `${id}-help`, problem && `${id}-problem`].filter(Boolean).join(" ") || undefined;
  const a11y = { id, "aria-describedby": described, "aria-invalid": problem ? true : undefined } as const;
  const words = (forInput: boolean) => (
    <div className="min-w-0">
      {forInput ? <label htmlFor={id} className="font-medium">{label}</label> : <p id={`${id}-label`} className="font-medium">{label}</p>}
      {help && <p id={`${id}-help`} className="text-[13px] leading-relaxed text-muted-foreground">{help}</p>}
    </div>
  );
  const why = problem && <p id={`${id}-problem`} role="alert" className="mt-1.5 text-[13px] text-destructive-ink">{problem}</p>;
  const text = String(value ?? "");

  return (
    <div data-setting={setting.name} className={cn(ROW, "scroll-my-28 transition-colors duration-1000", lit && "bg-secondary")}>
      {type === "boolean" && (
        <div className="flex items-center justify-between gap-6">
          {words(true)}
          <Switch {...a11y} checked={value === true} onCheckedChange={(on) => onChange(on)}
            className={cn("data-[size=default]:h-[26px] data-[size=default]:w-11 data-unchecked:bg-[color-mix(in_srgb,var(--foreground)_50%,var(--card))]",
              "after:-inset-y-2.5 [&_[data-slot=switch-thumb]]:size-5! [&_[data-slot=switch-thumb]]:mx-0.5")} />
        </div>
      )}
      {type === "number" && (
        <div className="flex items-center justify-between gap-6">
          {words(true)}
          <span className="flex shrink-0 items-center gap-2 text-muted-foreground">
            <input {...a11y} dir="ltr" inputMode="decimal" autoComplete="off" value={text} onChange={(e) => onChange(e.target.value)} className={cn(FIELD, "h-11 w-26 text-center md:h-10")} />
            {tx(setting, "unit")}
          </span>
        </div>
      )}
      {type === "text" && (
        <div className="grid items-start gap-x-6 gap-y-2 md:grid-cols-[12.5rem_minmax(0,1fr)]">
          {words(true)}
          <input {...a11y} dir={setting.ltr ? "ltr" : "auto"} placeholder={setting.placeholder} autoComplete="off" maxLength={500} value={text}
            onChange={(e) => onChange(e.target.value)} className={cn(FIELD, "h-11 md:h-10", setting.ltr && "rtl:text-right")} />
        </div>
      )}
      {type === "long_text" && (
        <div className="grid gap-2">
          {words(true)}
          <textarea {...a11y} dir="auto" rows={3} maxLength={500} value={text} onChange={(e) => onChange(e.target.value)} className={cn(FIELD, "min-h-20 resize-y py-2 leading-relaxed")} />
        </div>
      )}
      {type === "choice" && (
        <div role="radiogroup" aria-labelledby={`${id}-label`} aria-describedby={described} className="grid gap-3">
          {words(false)}
          <div className="grid grid-cols-2 gap-2">
            {setting.options!.map((o) => (
              <label key={o.value} className={cn("relative flex min-h-11 cursor-pointer flex-col justify-center rounded-lg border px-3.5 py-2 transition-colors has-focus-visible:ring-3 has-focus-visible:ring-ring/50",
                value === o.value ? "border-primary bg-secondary/50 ring-1 ring-primary" : cn(EDGE, "hover:bg-secondary/50"))}>
                <input type="radio" name={id} value={o.value} checked={value === o.value} onChange={() => onChange(o.value)} className="absolute inset-0 cursor-pointer opacity-0" />
                <span className={cn("font-medium", value === o.value && "text-primary")}>{tx(o, "label")}</span>
                {o.help && <span className="text-[13px] text-muted-foreground">{tx(o, "help")}</span>}
              </label>
            ))}
          </div>
        </div>
      )}
      {type === "fact" && (
        <div className="flex items-center justify-between gap-6">{words(false)}<span dir="auto" className="shrink-0 font-medium">{shown(setting, value)}</span></div>
      )}
      {why}
    </div>
  );
}

/** A row that opens somewhere else: another settings page, or (`away`) a screen of the work. */
export function GoRow({ to, name, label, help, now, away, lit }: {
  to: string; name?: string; label: string; help?: string; now?: string; away?: boolean; lit?: boolean;
}) {
  const { tenantTo } = useTenantNav();
  const { en } = useErpText();
  const Icon = away ? ExternalLink : en ? ChevronRight : ChevronLeft;
  return (
    <Link to={tenantTo(to)} data-setting={name} className={cn(ROW, "flex scroll-my-28 items-center justify-between gap-6 text-foreground transition-colors hover:bg-secondary/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring", lit && "bg-secondary")}>
      <span className="min-w-0">
        <span className="block font-medium">{label}</span>
        {help && <span className="block text-[13px] leading-relaxed text-muted-foreground">{help}</span>}
      </span>
      <span className="flex min-w-0 max-w-[45%] shrink-0 items-center gap-2 text-end text-muted-foreground"><span className="line-clamp-2 min-w-0">{now}</span><Icon className="size-4 shrink-0" aria-hidden /></span>
    </Link>
  );
}
