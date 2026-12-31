import { ChevronLeft, ChevronRight, ExternalLink, ImagePlus, Upload, Users } from "lucide-react";
import { useId, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/utils";
import { Button, EDGE } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { Switch } from "@/components/kit/switch";
import { useErpText } from "@app/lib/erpStrings";
import { opensAsPicture } from "@app/lib/pictures";
import { useTenantNav } from "@app/lib/tenant";
import { useDeclared, useShown } from "./data";
import { Roll } from "./Paper";
import type { Setting, SettingOption, SettingsColumn, SettingValue } from "./types";

// A field has the outlined button's edge: the usual input border is far lighter than 3:1.
export { EDGE };
export const FIELD = cn("w-full rounded-lg border bg-card px-3 text-base text-foreground outline-none placeholder:text-muted-foreground md:text-sm",
  "focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive aria-invalid:ring-1 aria-invalid:ring-destructive", EDGE);
export const PANEL = "overflow-hidden rounded-lg border border-border bg-card";
/** How wide a page's panels are. A list with columns of its own may take more. */
export const LINE = "max-w-[47.5rem]";
export const HELP = "text-[13px] leading-relaxed text-muted-foreground";
export const ROW = "border-t border-border px-4 py-3.5 text-sm leading-relaxed first:border-t-0 sm:px-5";

/** While they are on their way: a panel for each of `panels`, with that many rows, grey where the words and controls will be. */
export function RowsLoading({ panels = [4], className = LINE }: { panels?: number[]; className?: string }) {
  const { t } = useErpText();
  return (
    <div role="status" aria-label={t("جاري التحميل")} className={cn("space-y-5", className)}>
      {panels.map((rows, i) => (
        <div key={i} className={PANEL}>
          {Array.from({ length: rows }, (_, n) => (
            <div key={n} className={cn(ROW, "flex items-center gap-6")}>
              <div className="min-w-0 flex-1 space-y-2.5"><Skeleton className="h-4 w-36 max-w-[60%]" /><Skeleton className="h-3 w-72 max-w-[90%]" /></div>
              <Skeleton className="h-6 w-14 shrink-0" />
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

const TEXT = "grid items-start gap-x-6 gap-y-2 md:grid-cols-[12.5rem_minmax(0,1fr)]";
/** The width of a section's column of switches, for its heading and every row under it. */
export const COLUMN = "md:w-[8.75rem]";
const TEXT_AND_COLUMN = "grid items-start gap-x-6 gap-y-2 md:grid-cols-[11.875rem_minmax(0,1fr)_8.75rem]";
export const SWITCH = cn("data-[size=default]:h-[26px] data-[size=default]:w-11 data-unchecked:bg-[color-mix(in_srgb,var(--foreground)_50%,var(--card))]",
  "after:-inset-y-2.5 [&_[data-slot=switch-thumb]]:size-5! [&_[data-slot=switch-thumb]]:mx-0.5");
/** Types whose problem is said right under the field itself, before the switch beside it on a phone. */
const WRITTEN = ["text", "long_text", "image"];
/** A choice of more than these is a list to open. */
const IN_SIGHT = 4;
const PICTURES = ["image/png", "image/jpeg", "image/webp"], MOST_MB = 5;

/** What stands in the section's column beside a field: its switch, or an empty place that keeps the fields in line. */
export interface Beside { column: SettingsColumn; setting?: Setting; value?: SettingValue; onChange: (value: SettingValue) => void; problem?: string; lit?: boolean }

/** One setting, on one line: its name, what it changes, its control. `idle`: the switch it needs is off.
 * `asked`: the shop is asked to write it, so an empty one says what it costs. `own`: its control, drawn by its owner. */
export function SettingRow({ setting, value, onChange, problem, lit, beside, idle, asked, own }: {
  setting: Setting; value: SettingValue; onChange: (value: SettingValue) => void; problem?: string; lit?: boolean; beside?: Beside; idle?: boolean; asked?: boolean; own?: React.ReactNode;
}) {
  const id = useId();
  const tx = useDeclared();
  const shown = useShown();
  const { t } = useErpText();
  const label = tx(setting, "label"), help = tx(setting, "help"), missing = asked && !value ? tx(setting, "missing") : "";
  const { type } = setting, list = type === "choice" && setting.options!.length > IN_SIGHT;
  if (type === "link") return <GoRow to={setting.to!} name={setting.name} label={label} help={help} now={shown(setting, value)} away={!setting.to!.startsWith("/settings/")} lit={lit} />;

  const described = [help && `${id}-help`, missing && `${id}-missing`, problem && `${id}-problem`].filter(Boolean).join(" ") || undefined;
  const a11y = { id, "aria-describedby": described, "aria-invalid": problem ? true : undefined } as const;
  const words = (forInput: boolean) => (
    <div className="min-w-0">
      {forInput ? <label htmlFor={id} className="font-medium">{label}</label> : <p id={`${id}-label`} className="font-medium">{label}</p>}
      {help && type !== "image" && <p id={`${id}-help`} className="text-[13px] leading-relaxed text-muted-foreground">{help}</p>}
      {missing && <p id={`${id}-missing`} className="text-[13px] leading-relaxed text-warning-ink">{missing}</p>}
      {setting.told && <Told to={setting.told} />}
    </div>
  );
  const fields = beside ? TEXT_AND_COLUMN : TEXT;
  const longest = setting.max ?? 500, short = !setting.options?.some((o) => o.help);
  const ready = setting.suggest && !value && (
    <button type="button" onClick={() => { onChange(setting.suggest!); document.getElementById(id)?.focus(); }}
      className={cn("mt-2 block min-h-11 w-full rounded-lg border border-dashed px-3 py-2 text-start text-[13px] leading-relaxed transition-colors hover:bg-secondary/50 focus-visible:outline-2 focus-visible:outline-ring md:min-h-0", EDGE)}>
      <span className="text-muted-foreground">{t("جملة جاهزة:")}</span> <bdi>«{setting.suggest}»</bdi>
    </button>
  );
  const why = problem && <p id={`${id}-problem`} role="alert" className="mt-1.5 text-[13px] text-destructive-ink">{problem}</p>;
  const text = String(value ?? "");

  const row = cn(ROW, "scroll-my-28 transition-colors duration-1000", lit && "bg-secondary");
  if (own) return <div data-setting={setting.name} role="group" aria-labelledby={`${id}-label`} aria-describedby={described} className={cn(row, "grid gap-3")}>{words(false)}{own}{why}</div>;
  return (
    <div data-setting={setting.name} className={row}>
      {type === "boolean" && (
        <div className="flex items-center justify-between gap-6">
          {words(true)}
          <Switch {...a11y} checked={value === true} disabled={idle} onCheckedChange={(on) => onChange(on)} className={SWITCH} />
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
      {list && (
        <div className="flex items-center justify-between gap-6">
          {words(true)}
          <select {...a11y} value={text} onChange={(e) => onChange(e.target.value)} className={cn(FIELD, "h-11 w-auto min-w-34 shrink-0 cursor-pointer md:h-10")}>
            {!text && <option value="" disabled>{t("اختار")}</option>}
            {setting.options!.map((o) => <option key={o.value} value={o.value}>{tx(o, "label")}</option>)}
          </select>
        </div>
      )}
      {type === "hours" && (
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2.5">
          {words(true)}
          <Hours id={id} label={label} described={described} wrong={!!problem} value={text} onChange={onChange} />
        </div>
      )}
      {type === "text" && (
        <div className={fields}>
          {words(true)}
          <div>
            <input {...a11y} dir={setting.ltr ? "ltr" : "auto"} placeholder={setting.placeholder} autoComplete="off" maxLength={longest} value={text}
              onChange={(e) => onChange(e.target.value)} className={cn(FIELD, "h-11 md:h-10", setting.ltr && "rtl:text-right")} />
            {ready}
            {why}
          </div>
          {beside && <BesideSwitch {...beside} field={setting} written={!!text.trim()} />}
        </div>
      )}
      {type === "long_text" && (
        <div className={fields}>
          {words(true)}
          <div>
            <textarea {...a11y} dir="auto" rows={2} maxLength={longest} value={text} onChange={(e) => onChange(e.target.value)} className={cn(FIELD, "block min-h-20 resize-y py-2 leading-relaxed")} />
            {ready}
            {why}
          </div>
          {beside && <BesideSwitch {...beside} field={setting} written={!!text.trim()} />}
        </div>
      )}
      {type === "image" && (
        <div className={fields}>
          {words(false)}
          <div>
            <Picture id={id} what={label} help={help} described={described} value={text} onChange={onChange} />
            {why}
          </div>
          {beside && <BesideSwitch {...beside} field={setting} written={!!text} />}
        </div>
      )}
      {type === "choice" && !list && (
        <div role="radiogroup" aria-labelledby={`${id}-label`} aria-describedby={described}
          className={cn("grid gap-3", short && "sm:flex sm:items-center sm:justify-between sm:gap-6")}>
          {words(false)}
          <Choices options={setting.options!} value={String(value)} onChange={onChange} short={short} />
        </div>
      )}
      {type === "many" && (
        <div role="group" aria-labelledby={`${id}-label`} aria-describedby={described} className="grid gap-3">
          {words(false)}
          <Several options={setting.options!} value={text} onChange={onChange} most={setting.max} />
        </div>
      )}
      {type === "notice" && <div className="flex items-center justify-between gap-6">{words(false)}<span className="shrink-0 text-muted-foreground">{t("دايمًا")}</span></div>}
      {type === "fact" && (
        <div className="flex items-center justify-between gap-6">{words(false)}<span dir="auto" className="shrink-0 font-medium">{shown(setting, value)}</span></div>
      )}
      {!WRITTEN.includes(type) && why}
    </div>
  );
}

/** One setting of one thing in a list (`of`: its name), beside it: a number and its unit. `rests`: that thing
 * isn't allowed what the setting is about, so it says so and takes nothing. */
export function AskedOf({ setting, name, of, value, onChange, problem, lit, rests }: {
  setting: Setting; name: string; of: string; value: SettingValue; onChange: (value: SettingValue) => void; problem?: string; lit?: boolean; rests?: boolean;
}) {
  const id = useId();
  const tx = useDeclared();
  const label = tx(setting, "label");
  return (
    <div data-setting={name} className={cn("scroll-my-28 rounded-md transition-colors duration-1000", lit && "bg-secondary")}>
      <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
        <label htmlFor={id}>{label}</label>
        <input id={id} disabled={rests} dir="ltr" inputMode="decimal" autoComplete="off" value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} aria-label={`${label}: ${of}`}
          aria-invalid={problem ? true : undefined} aria-describedby={problem ? `${id}-problem` : rests ? `${id}-rests` : undefined} className={cn(FIELD, "h-11 w-20 text-center disabled:cursor-not-allowed disabled:opacity-50 md:h-10")} />
        {tx(setting, "unit")}
        {rests && <span id={`${id}-rests`} role="status">{tx(setting, "not_granted")}</span>}
      </div>
      {problem && <p id={`${id}-problem`} role="alert" className="mt-1.5 max-w-56 text-[13px] text-destructive-ink">{problem}</p>}
    </div>
  );
}

/** The switch about a field, in the section's column. With nothing written there is nothing to switch on. */
function BesideSwitch({ column, setting, value, onChange, problem, lit, field, written }: Beside & { field: Setting; written: boolean }) {
  const id = useId();
  const tx = useDeclared();
  const { t } = useErpText();
  if (!setting) return <span className="max-md:hidden" />;
  const on = written && value === true;
  return (
    <div data-setting={setting.name} className={cn("scroll-my-28 rounded-md transition-colors duration-1000", lit && "bg-secondary")}>
      <div className="flex min-h-11 items-center gap-2 text-[13px] text-muted-foreground max-md:justify-between md:min-h-10">
        <span className="md:hidden">{tx(column, "label")}</span>
        <Switch aria-label={tx(setting, "label")} aria-describedby={problem ? `${id}-problem` : undefined} checked={on} disabled={!written} onCheckedChange={(now) => onChange(now)} className={SWITCH} />
        <span className="max-md:hidden">{written ? tx(column, on ? "on" : "off") : t(field.type === "image" ? "ارفعه الأول" : "اكتبه الأول")}</span>
      </div>
      {problem && <p id={`${id}-problem`} role="alert" className="text-[13px] text-destructive-ink">{problem}</p>}
    </div>
  );
}

/** A picture: what is there, and a button to put one or change it. It goes with the page's save, like any other value. */
function Picture({ id, what, help, described, value, onChange }: { id: string; what: string; help: string; described?: string; value: string; onChange: (value: string) => void }) {
  const { tf, t, en } = useErpText();
  const file = useRef<HTMLInputElement>(null);
  const [wrong, setWrong] = useState("");
  const named = { what: en ? what.toLowerCase() : what };
  const take = async (picked: File | undefined) => {
    if (!picked) return;
    if (!PICTURES.includes(picked.type)) return setWrong(t("النوع ده مش مدعوم. ارفع PNG أو JPG أو WebP."));
    if (picked.size > MOST_MB * 1024 * 1024) return setWrong(tf("الصورة أكبر من {n} ميجا.", { n: MOST_MB }));
    if (!(await opensAsPicture(picked))) return setWrong(t("الملف ده مش صورة، حتى لو اسمه كده. اختار صورة بتفتح عندك."));
    setWrong("");
    const reader = new FileReader();
    reader.onload = () => onChange(String(reader.result));
    reader.onerror = () => setWrong(t("الصورة ماتقريتش. جرّب صورة تانية."));
    reader.readAsDataURL(picked);
  };
  return (
    <div>
      <div className="flex items-center gap-3.5">
        <span className={cn("grid size-14 shrink-0 place-items-center overflow-hidden rounded-lg border text-muted-foreground", value ? "bg-white" : "border-dashed", EDGE)}>
          {value ? <img src={value} alt={what} className="size-full object-contain" /> : <ImagePlus className="size-6" aria-hidden />}
        </span>
        <div className="flex flex-wrap items-center gap-x-1">
          <Button id={id} type="button" variant="outline" data-control aria-describedby={described} className="h-11 bg-card md:h-10" onClick={() => file.current?.click()}>
            <Upload className="size-4" aria-hidden />{tf(value ? "غيّر {what}" : "ارفع {what}", named)}
          </Button>
          {value && <Button type="button" variant="ghost" className="h-11 md:h-10" onClick={() => { setWrong(""); onChange(""); }}>{tf("شيل {what}", named)}</Button>}
        </div>
      </div>
      <input ref={file} type="file" hidden accept={PICTURES.join(",")} onChange={(e) => { void take(e.target.files?.[0]); e.target.value = ""; }} />
      {help && <p id={`${id}-help`} className="mt-1.5 text-[13px] leading-relaxed text-muted-foreground">{help}</p>}
      {wrong && <p role="alert" className="mt-1.5 text-[13px] text-destructive-ink">{wrong}</p>}
    </div>
  );
}

/** From when to when, as "10:00-18:00". One end alone goes as it is ("10:00-"), and the server says what is missing. */
function Hours({ id, label, described, wrong, value, onChange }: { id: string; label: string; described?: string; wrong: boolean; value: string; onChange: (value: string) => void }) {
  const { t, named } = useErpText();
  const [from = "", to = ""] = value.split("-");
  const box = (which: string, at: string, change: (at: string) => string, own?: string) => (
    <input id={own} type="time" value={at} aria-label={`${label}: ${which}`} aria-describedby={described} aria-invalid={wrong || undefined}
      onChange={(e) => { const next = change(e.target.value); onChange(next === "-" ? "" : next); }} className={cn(FIELD, "h-11 w-32 md:h-10")} />
  );
  return (
    <span className="flex shrink-0 items-center gap-2 text-muted-foreground">
      {box(named("من", "from"), from, (at) => `${at}-${to}`, id)}{t("لـ")}{box(t("لحد"), to, (at) => `${from}-${at}`)}
    </span>
  );
}

/** One of a few, each with what it means; `short` ones stand in a line. */
export function Choices<T extends string>({ options, value, onChange, short }: { options: (SettingOption & { value: T })[]; value: T; onChange: (value: T) => void; short?: boolean }) {
  const name = useId();
  const tx = useDeclared();
  return (
    <div className={short ? "flex shrink-0 flex-wrap gap-2" : "grid grid-cols-2 gap-2"}>
      {options.map((o) => (
        <label key={o.value} className={cn("relative flex min-h-11 cursor-pointer items-center gap-3.5 rounded-lg border px-3.5 py-2 transition-colors has-focus-visible:ring-3 has-focus-visible:ring-ring/50", short ? "md:min-h-10" : !o.mm && "items-start",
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

/** Any of a few short options, `most` of them at once: the days of the week. The value is theirs in order, "fri,sat". */
function Several({ options, value, onChange, most = options.length }: { options: SettingOption[]; value: string; onChange: (value: string) => void; most?: number }) {
  const tx = useDeclared();
  const picked = value ? value.split(",") : [];
  return (
    <div className="flex flex-wrap gap-2">
      {options.map((o) => {
        const on = picked.includes(o.value), full = !on && picked.length >= most;
        return (
          <label key={o.value} className={cn("relative flex min-h-11 items-center rounded-lg border px-3.5 py-2 font-medium transition-colors has-focus-visible:ring-3 has-focus-visible:ring-ring/50 md:min-h-10",
            on ? "border-primary bg-secondary/50 text-primary ring-1 ring-primary" : cn(EDGE, full ? "text-muted-foreground" : "hover:bg-secondary/50"))}>
            <input type="checkbox" checked={on} disabled={full} className="absolute inset-0 cursor-pointer opacity-0 disabled:cursor-default"
              onChange={() => onChange(options.map((x) => x.value).filter((v) => (v === o.value ? !on : picked.includes(v))).join(","))} />
            {tx(o, "label")}
          </label>
        );
      })}
    </div>
  );
}

/** Whoever a notice goes to, by name. */
function Told({ to }: { to: { ar: string; en: string } }) {
  const { t, en } = useErpText();
  const names = en ? to.en : to.ar;
  return (
    <span className="flex gap-1.5 text-[13px] leading-relaxed text-muted-foreground">
      <Users className="mt-1 size-3.5 shrink-0" role="img" aria-label={t("بيوصل لـ")} />
      <span className="min-w-0">{names || t("مفيش حد معاه الصلاحية دي دلوقتي.")}</span>
    </span>
  );
}

/** A row that opens somewhere else: another settings page, or (`away`) a screen of the work. */
export function GoRow({ to, name, label, help, now, away, told, lit }: {
  to: string; name?: string; label: string; help?: string; now?: string; away?: boolean; told?: { ar: string; en: string }; lit?: boolean;
}) {
  const { tenantTo } = useTenantNav();
  const { en } = useErpText();
  const Icon = away ? ExternalLink : en ? ChevronRight : ChevronLeft;
  return (
    <Link to={tenantTo(to)} data-setting={name} className={cn(ROW, "flex scroll-my-28 items-center justify-between gap-6 text-foreground transition-colors hover:bg-secondary/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring", lit && "bg-secondary")}>
      <span className="min-w-0">
        <span className="block font-medium">{label}</span>
        {help && <span className="block text-[13px] leading-relaxed text-muted-foreground">{help}</span>}
        {told && <Told to={told} />}
      </span>
      <span className="flex min-w-0 max-w-[45%] shrink-0 items-center gap-2 text-end text-muted-foreground"><span className="line-clamp-2 min-w-0">{now}</span><Icon className="size-4 shrink-0" aria-hidden /></span>
    </Link>
  );
}
