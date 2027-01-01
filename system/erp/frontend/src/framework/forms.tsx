/**
 * Record forms as the workspace arranged them (ADR-006 phase 5). /settings/forms/<record> gives
 * the sections and fields: built-in ones (the page supplies their controls) and custom ones
 * (rendered here by type, values in the record's `extra`). The builder edits the arrangement.
 * Fields and sections carry their English name (label_en); an English screen shows it, and the
 * owner's own name as written when it has none, marked lang="ar" (E1-06b).
 */
import { useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { latinDigits, readSignedAmount } from "@/lib/format";
import { Input, Select } from "@/components/ui";
import { Skeleton } from "@/components/kit/skeleton";
import { Switch } from "@/components/kit/switch";
import { Textarea } from "@/components/kit/textarea";
import { cn } from "@/lib/utils";
import { MASK, optionLabel, optionValue, type FieldDef } from "@app/lib/workspace";
import { erpNamed, useErpText } from "@app/lib/erpStrings";
import type { Locale } from "@/i18n";
import "./formStrings";

export type { FieldType } from "@app/lib/workspace";
export interface FormField extends Omit<FieldDef, "type" | "label" | "label_en"> {
  label: string;
  label_en?: string | null;
  builtin: boolean;
  locked: boolean;
  type?: FieldDef["type"];
}
export interface FormSection { id: string; label: string; label_en?: string | null; fields: FormField[] }
export interface RecordForm {
  record: string; label: string; label_en?: string | null; custom: boolean; sections: FormSection[]; hidden: FormField[];
}
export type ExtraValues = Record<string, unknown>;

export function useRecordForm(record: string) {
  return useQuery({
    queryKey: ["record-form", record],
    queryFn: () => api.get<RecordForm>(`/settings/forms/${record}`),
    staleTime: 5 * 60_000,
  });
}

/** Custom field values to send: empty ones left out (the server clears them). */
export function cleanExtra(values: ExtraValues): ExtraValues {
  return Object.fromEntries(Object.entries(values).filter(([, v]) => v !== "" && v !== undefined && v !== null));
}

/** Required custom fields still empty (their labels in the screen's language), to block saving early. */
export function missingRequired(form: RecordForm | undefined, values: ExtraValues, locale: Locale = "ar"): string[] {
  return (form?.sections ?? []).flatMap((s) => s.fields)
    .filter((f) => !f.builtin && f.required && !f.readonly
      && (values[f.key] === undefined || values[f.key] === "" || (Array.isArray(values[f.key]) && !(values[f.key] as unknown[]).length)))
    .map((f) => erpNamed(locale, f.label, f.label_en));
}

/** A custom field's control by its type. A sensitive value the server masked shows empty with a
 * hint; it is sent back as MASK (the server keeps the stored value) until the user types a new one. */
export function CustomFieldInput({ field, value, onChange, id, describedBy }: {
  field: FormField; value: unknown; onChange: (v: unknown) => void; id: string; describedBy?: string;
}) {
  const { locale, t, lang } = useErpText();
  const disabled = !!field.readonly;
  const masked = field.sensitive && value === MASK;
  const text = masked ? "" : ((value as string | number | undefined) ?? "");
  // A browser would offer the next customer the last one's; and «1234!» would read «!1234» from the right.
  const kept = { "aria-describedby": describedBy, ...(field.sensitive && { autoComplete: "off", spellCheck: false, dir: "auto" }) };
  const hint = masked ? t("•••• محفوظ ومخفي، اكتب لتغييره") : undefined;
  switch (field.type) {
    case "bool":
      return (
        <div className="flex h-9 items-center">
          <Switch id={id} checked={value === true} onCheckedChange={(v: boolean) => onChange(v)} disabled={disabled} />
        </div>
      );
    case "choice":
      return (
        <Select id={id} value={masked ? "" : (value as string) ?? ""} onChange={(e) => onChange(e.target.value)} disabled={disabled}>
          <option value="">{masked ? MASK : t("— اختر —")}</option>
          {(field.options ?? []).map((o) => (
            <option key={optionValue(o)} value={optionValue(o)} lang={lang(optionLabel(o, locale))}>{optionLabel(o, locale)}</option>
          ))}
        </Select>
      );
    case "multi_choice": {
      const picked = Array.isArray(value) ? (value as string[]) : [];
      return (
        <div id={id} role="group" className="flex min-h-9 flex-wrap items-center gap-x-4 gap-y-1">
          {(field.options ?? []).map((o) => (
            <label key={optionValue(o)} className="inline-flex items-center gap-1.5 text-sm" lang={lang(optionLabel(o, locale))}>
              <input type="checkbox" className="size-4 accent-primary" disabled={disabled} checked={picked.includes(optionValue(o))}
                     onChange={(e) => onChange(e.target.checked ? [...picked, optionValue(o)] : picked.filter((v) => v !== optionValue(o)))} />
              {optionLabel(o, locale)}
            </label>
          ))}
        </div>
      );
    }
    case "number":
    case "money":
      return <Input id={id} {...kept} className="num" inputMode="decimal" dir="ltr" value={text} placeholder={hint ?? (field.type === "money" ? "0.00" : undefined)}
                    disabled={disabled} onChange={(e) => onChange(latinDigits(e.target.value))}
                    onBlur={() => { const read = readSignedAmount(String(text), 6); if (read) onChange(read.toString()); }} />;
    case "date":
      return <Input id={id} type="date" className="num" value={text} disabled={disabled} onChange={(e) => onChange(e.target.value)} />;
    case "long_text":
      return <Textarea id={id} {...kept} rows={3} maxLength={4000} value={text} placeholder={hint} disabled={disabled} onChange={(e) => onChange(e.target.value)} />;
    case "reference":
    case "structured":
      return null; // edited by the screen the variant ships, never as raw text
    default:
      return <Input id={id} {...kept} maxLength={500} value={text} placeholder={hint} disabled={disabled} onChange={(e) => onChange(e.target.value)} />;
  }
}

/**
 * The form's fields in the workspace's sections. `builtin` maps a built-in field's key to its
 * control (the page keeps its own state and validation); `required` marks built-in ones with *.
 * Until the layout loads, or if it can't, the built-in controls show in the page's order.
 * `first`: the fields shown at once, in this order, with the workspace's own required ones; the
 * others wait under «تفاصيل أكتر», which starts open with `detailsOpen` and ends with `more`.
 */
export function RecordFormFields({ record, builtin, required = [], wide = [], extra, onExtra, first, detailsOpen = false, more }: {
  record: string;
  builtin: Record<string, ReactNode>;
  required?: string[];
  wide?: string[];
  extra: ExtraValues;
  onExtra: (values: ExtraValues) => void;
  first?: string[];
  detailsOpen?: boolean;
  more?: ReactNode;
}) {
  const form = useRecordForm(record);
  const { named, lang, t } = useErpText();
  const [details, setDetails] = useState(detailsOpen);
  if (form.isLoading) {
    return <div className="flex flex-col gap-3" aria-busy="true">{Object.keys(builtin).slice(0, 3).map((k) => <Skeleton key={k} className="h-14 w-full" />)}</div>;
  }
  const sections: FormSection[] = form.data?.sections ?? [{
    id: "main", label: "", fields: Object.keys(builtin).map((key) => ({ key, label: key, builtin: true, locked: false })),
  }];
  const many = sections.length > 1;
  const field = (f: FormField) => {
    const control = f.builtin ? builtin[f.key] : (
      <CustomFieldInput id={`f-${record}-${f.key}`} field={f} value={extra[f.key]} onChange={(v) => onExtra({ ...extra, [f.key]: v })} />
    );
    if (control === undefined) return null; // a built-in field this page doesn't edit
    if (!f.builtin && (f.type === "reference" || f.type === "structured")) return null;
    const star = f.builtin ? required.includes(f.key) : f.required && !f.readonly;
    const full = wide.includes(f.key) || f.key === "name" || f.type === "long_text" || f.type === "multi_choice";
    const label = named(f.label, f.label_en);
    return (
      <div key={f.key} className={cn("min-w-0", full && (first?.includes(f.key) ? "col-span-2" : "sm:col-span-2"))}>
        <label htmlFor={`f-${record}-${f.key}`} className="mb-1.5 block text-xs font-semibold text-foreground">
          <span lang={lang(label)}>{label}</span>{star && " *"}
        </label>
        {control}
      </div>
    );
  };
  const all = sections.flatMap((s) => s.fields);
  const top = first ? [
    ...first.flatMap((key) => all.filter((f) => f.builtin && f.key === key)),
    ...all.filter((f) => !f.builtin && f.required && !f.readonly),
  ] : [];
  const rest = sections.map((s) => ({ ...s, fields: s.fields.filter((f) => !top.includes(f)) })).filter((s) => s.fields.length);
  const shown = !first || details;
  return (
    // 44 px controls on a phone, the kit's own height elsewhere.
    <div className="flex flex-col gap-4 max-sm:[&_input:not([type=checkbox])]:h-11 max-sm:[&_select]:h-11">
      {first && <div className="grid grid-cols-2 gap-3">{top.map(field)}</div>}
      {first && rest.length > 0 && (
        <button type="button" aria-expanded={details} onClick={() => setDetails(!details)}
                className="flex min-h-11 items-center justify-between gap-2 rounded-lg border border-border px-3 text-sm font-semibold text-foreground hover:bg-muted">
          {t("تفاصيل أكتر")}
          <ChevronDown aria-hidden="true" className={cn("size-4 shrink-0 transition-transform", details && "rotate-180")} />
        </button>
      )}
      {shown && rest.map((s) => (
        <fieldset key={s.id} className={cn("flex flex-col gap-3", many && "rounded-lg border border-border/70 p-3")}>
          {many && <legend className="px-1 text-xs font-bold text-muted-foreground" lang={lang(named(s.label, s.label_en))}>{named(s.label, s.label_en)}</legend>}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {s.fields.map(field)}
          </div>
        </fieldset>
      ))}
      {shown && more}
    </div>
  );
}
