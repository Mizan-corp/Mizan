/** A ticket's private values: the device's password, or a «سرّية» field the shop added. The ticket says only that one is kept;
 * it is read on its own, by who may, and the activity log keeps that they opened it. They type it later, or change it, too. */
import { useEffect, useState } from "react";
import { Button } from "@/components/kit/button";
import { useAuth } from "@/stores/auth";
import { CustomFieldInput } from "@app/framework/forms";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { MASK, type FieldDef } from "@app/lib/workspace";
import type { RepairsClient, Ticket } from "../api";
import { fieldLabel, fieldText, TOUCH } from "../ticketView";

export const isKept = (field: FieldDef, ticket: Ticket) => !!field.sensitive && !field.hidden && ticket.extra?.[field.key] === MASK;

const mayOpen = (field: FieldDef, can: (p: string) => boolean) => can([...(field.opens_with ?? []), "privacy"].join("|"));

/** The private fields this ticket has a line for: those kept, and while it is open (`writes`) those its reader may still type. */
export const usePrivate = (fields: FieldDef[], ticket: Ticket | undefined, writes: boolean): FieldDef[] => {
  const can = useAuth((s) => s.can);
  return !ticket ? [] : fields.filter((f) => isKept(f, ticket)
    || (writes && !!f.sensitive && !f.hidden && !f.readonly && f.type !== "reference" && f.type !== "structured" && mayOpen(f, can)));
};

/** What was opened or typed stays in this line only, and goes with the page. */
export function PrivateValue({ field, ticket, api, onSaved }: {
  field: FieldDef; ticket: Ticket; api: RepairsClient; /** There while the ticket is open, for who works on it. */ onSaved?: (ticket: Ticket) => void;
}) {
  const lang = useUILang();
  const can = useAuth((s) => s.can);
  const [value, setValue] = useState<string | null>(null);
  const [typed, setTyped] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const kept = isKept(field, ticket), typing = typed !== null, id = `private-${field.key}`;
  useEffect(() => { if (typing) document.getElementById(id)?.focus(); }, [typing, id]);
  if (!mayOpen(field, can)) return <>{MASK} <span className="text-muted-foreground">{t("(سرّي)")}</span></>;
  const press = async () => {
    if (value !== null) return setValue(null);
    setBusy(true);
    setError("");
    try {
      setValue(fieldText(field, (await api.openPrivate(ticket.id, field.key)).value, lang));
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : t("مقدرناش نفتحه. جرّب تاني."));
    } finally {
      setBusy(false);
    }
  };
  const label = fieldLabel(field, lang);
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    if (typed === "" || (Array.isArray(typed) && !typed.length)) return setError(t("اكتبه الأول."));
    setBusy(true);
    setError("");
    try {
      onSaved!((await api.writePrivate(ticket.id, field.key, typed)).item);
      setTyped(null);
      setValue(null);
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : t("مقدرناش نحفظ. جرّب تاني."));
    } finally {
      setBusy(false);
    }
  };
  if (onSaved && typing) {
    return (
      <form dir={lang === "en" ? "ltr" : "rtl"} className="flex flex-col gap-2" onSubmit={save}>
        <label htmlFor={id} className="sr-only">{label}</label>
        <CustomFieldInput id={id} field={{ ...field, label, builtin: false, locked: false }} value={typed} onChange={(v) => { setTyped(v); setError(""); }} describedBy={field.kept_until ? `${id}-kept` : undefined} />
        {field.kept_until && <KeptUntil id={`${id}-kept`} />}
        {error && <span role="alert" className="text-destructive-ink">{error}</span>}
        <span className="flex flex-wrap gap-2">
          <Button type="submit" className={TOUCH} variant="outline" disabled={busy}>{t("احفظ")}</Button>
          <Button type="button" className={TOUCH} variant="ghost" disabled={busy} onClick={() => { setTyped(null); setError(""); }}>{t("إلغاء")}</Button>
        </span>
      </form>
    );
  }
  return (
    <span dir={lang === "en" ? "ltr" : "rtl"} className="flex flex-wrap items-center gap-2">
      {kept ? <>
        <bdi className={value === null ? undefined : "min-w-0 break-all font-mono text-base select-all"}>{value ?? MASK}</bdi>
        <Button type="button" className={TOUCH} variant="outline" disabled={busy} aria-label={tf(value === null ? "وريني {field}" : "اخفي {field}", { field: label })}
          onClick={() => void press()}>{t(value === null ? "وريني" : "اخفيه")}</Button>
      </> : <span className="text-muted-foreground">{t("مش مكتوب")}</span>}
      {onSaved && <Button type="button" className={TOUCH} variant="outline" disabled={busy} aria-label={tf(kept ? "غيّر {field}" : "اكتب {field}", { field: label })}
        onClick={() => { setTyped(field.type === "bool" ? false : field.type === "multi_choice" ? [] : ""); setError(""); }}>{t(kept ? "غيّره" : "اكتبه")}</Button>}
      {error && <span role="alert" className="text-destructive-ink">{error}</span>}
    </span>
  );
}

/** Under the box it is typed in. */
export function KeptUntil({ id }: { id: string }) {
  return <p id={id} className="m-0 mt-1.5 text-xs text-muted-foreground">{t("بيفتحه اللي شغال على الجهاز بس، ومابيتطبعش. وبيتمسح لما الجهاز يتسلّم.")}</p>;
}

/** Before the ticket closes: what it won't have any more. */
export function WipedNow({ ticket, fields }: { ticket: Ticket; fields: FieldDef[] }) {
  const lang = useUILang();
  const gone = fields.filter((f) => f.kept_until === "closed" && isKept(f, ticket)).map((f) => fieldLabel(f, lang));
  return gone.length ? <p className="m-0 text-sm text-muted-foreground">{tf("هيتمسح من التذكرة: {fields}.", { fields: gone.join(lang === "en" ? ", " : "، ") })}</p> : null;
}
