import { ChevronLeft, ChevronRight, ExternalLink } from "lucide-react";
import { useId } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/utils";
import { Switch } from "@/components/kit/switch";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { useDeclared, useShown } from "./data";
import { Roll } from "./Paper";
import type { Setting, SettingOption, SettingValue } from "./types";

// A field's edge has to be seen (3:1, WCAG 1.4.11) in every theme: the usual input border is far lighter.
const EDGE = "border-[color-mix(in_srgb,var(--foreground)_50%,var(--card))]";
const FIELD = cn("w-full rounded-lg border bg-card px-3 text-base text-foreground outline-none placeholder:text-muted-foreground md:text-sm",
  "focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive aria-invalid:ring-1 aria-invalid:ring-destructive", EDGE);
const ROW = "border-t border-border px-4 py-3.5 text-sm leading-relaxed first:border-t-0 sm:px-5";

const TEXT = "grid items-start gap-x-6 gap-y-2 md:grid-cols-[12.5rem_minmax(0,1fr)]";

/** One setting, on one line: its name, what it changes, its control. */
export function SettingRow({ setting, value, onChange, problem, lit }: {
  setting: Setting; value: SettingValue; onChange: (value: SettingValue) => void; problem?: string; lit?: boolean;
}) {
  const id = useId();
  const tx = useDeclared();
  const shown = useShown();
  const { t } = useErpText();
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
  const longest = setting.max ?? 500, short = !setting.options?.some((o) => o.help);
  const ready = setting.suggest && !value && (
    <button type="button" onClick={() => { onChange(setting.suggest!); document.getElementById(id)?.focus(); }}
      className={cn("mt-2 block min-h-11 w-full rounded-lg border border-dashed px-3 py-2 text-start text-[13px] leading-relaxed transition-colors hover:bg-secondary/50 focus-visible:outline-2 focus-visible:outline-ring md:min-h-0", EDGE)}>
      <span className="text-muted-foreground">{t("جملة جاهزة:")}</span> <bdi>«{setting.suggest}»</bdi>
    </button>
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
        <div className={TEXT}>
          {words(true)}
          <div>
            <input {...a11y} dir={setting.ltr ? "ltr" : "auto"} placeholder={setting.placeholder} autoComplete="off" maxLength={longest} value={text}
              onChange={(e) => onChange(e.target.value)} className={cn(FIELD, "h-11 md:h-10", setting.ltr && "rtl:text-right")} />
            {ready}
          </div>
        </div>
      )}
      {type === "long_text" && (
        <div className={TEXT}>
          {words(true)}
          <div>
            <textarea {...a11y} dir="auto" rows={2} maxLength={longest} value={text} onChange={(e) => onChange(e.target.value)} className={cn(FIELD, "block min-h-20 resize-y py-2 leading-relaxed")} />
            {ready}
          </div>
        </div>
      )}
      {type === "choice" && (
        <div role="radiogroup" aria-labelledby={`${id}-label`} aria-describedby={described}
          className={cn("grid gap-3", short && "sm:flex sm:items-center sm:justify-between sm:gap-6")}>
          {words(false)}
          <Choices options={setting.options!} value={String(value)} onChange={onChange} short={short} />
        </div>
      )}
      {type === "fact" && (
        <div className="flex items-center justify-between gap-6">{words(false)}<span dir="auto" className="shrink-0 font-medium">{shown(setting, value)}</span></div>
      )}
      {why}
    </div>
  );
}

/** One of a few, each with what it means; `short` ones stand in a line. */
export function Choices<T extends string>({ options, value, onChange, short }: { options: (SettingOption & { value: T })[]; value: T; onChange: (value: T) => void; short?: boolean }) {
  const name = useId();
  const tx = useDeclared();
  return (
    <div className={short ? "flex shrink-0 flex-wrap gap-2" : "grid grid-cols-2 gap-2"}>
      {options.map((o) => (
        <label key={o.value} className={cn("relative flex min-h-11 cursor-pointer items-center gap-3.5 rounded-lg border px-3.5 py-2 transition-colors has-focus-visible:ring-3 has-focus-visible:ring-ring/50", short && "md:min-h-10",
          value === o.value ? "border-primary bg-secondary/50 text-primary ring-1 ring-primary" : cn(EDGE, "hover:bg-secondary/50"))}>
          <input type="radio" name={name} value={o.value} checked={value === o.value} onChange={() => onChange(o.value)} className="absolute inset-0 cursor-pointer opacity-0" />
          {o.mm && <Roll mm={o.mm} />}
          <span className="min-w-0">
            <span className="block font-medium">{tx(o, "label")}</span>
            {o.help && <span className="block text-[13px] text-muted-foreground">{tx(o, "help")}</span>}
          </span>
        </label>
      ))}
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
