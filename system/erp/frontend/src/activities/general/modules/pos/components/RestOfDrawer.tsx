// What was counted and isn't left in the drawer when a shift closes: where it went (server: pos/rest.py).
import { D, moneyEGP } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import "../shiftStrings";

export interface Rest { left: string | null; amount: string; to: "safe" | "person" | null; name: string | null }
/** `safe`: where it goes with a manager when nobody says. */
export interface Places { safes: { id: string; name: string }[]; safe: string | null; approvers: { id: string; full_name: string }[] }

/** What the closing sends: "drawer", "safe:<id>", "person:<id>", or "" when nobody said. */
export function restTo(said: string): { to: string; id?: string } | null {
  const [to, id] = said.split(":");
  return to ? { to, ...(id && { id }) } : null;
}

/** Asked and never insisted on: with no answer the shift closes and says that nobody said. */
export function RestQuestion({ counted, left, amount, places, manager, value, onChange }: {
  counted: string; left: string; amount: string; places: Places | undefined; manager: boolean; value: string; onChange: (v: string) => void;
}) {
  const { t, tf } = useErpText();
  const choices = [
    ["drawer", t("لسه في الدرج")],
    ...(places?.safes ?? []).map((s) => [`safe:${s.id}`, tf("في {name}", { name: `\u2068${s.name}\u2069` })]),
    ...(places?.approvers ?? []).map((p) => [`person:${p.id}`, tf("مع {name}", { name: `\u2068${p.full_name}\u2069` })]),
  ] as [string, string][];
  return (
    <fieldset className="rounded-xl border border-line bg-secondary/30 p-3">
      <legend className="sr-only">{t("الباقي راح فين؟")}</legend>
      <p className="mb-2 text-sm font-semibold">{tf("عدّيت {counted} وهتسيب {left}. الـ {amount} راحت فين؟", { counted, left, amount })}</p>
      <div className={`grid gap-2 sm:grid-cols-2 ${choices.length > 6 ? "-m-1 max-h-72 overflow-y-auto p-1" : ""}`}>
        {choices.map(([id, name]) => (
          <label key={id} className={`flex min-h-11 items-center gap-2.5 rounded-lg border bg-card px-3 text-sm font-medium has-focus-visible:ring-2 has-focus-visible:ring-ring ${value === id ? "border-primary bg-primary/8" : "border-input"}`}>
            <input type="radio" name="rest-to" className="size-4 accent-primary" checked={value === id} onChange={() => onChange(id)} />
            <span className="min-w-0 [overflow-wrap:anywhere]">{name}</span>
          </label>
        ))}
      </div>
      {!value && <p className="mt-2 text-[13px] text-muted-foreground">{manager
        ? t("ممكن تقفل من غير ما تختار، وهيتكتب في الوردية إنها مع المدير اللي اعتمد.")
        : t("ممكن تقفل من غير ما تختار، وهيتكتب في الوردية إن ما اتقالش راحت فين.")}</p>}
    </fieldset>
  );
}

/** The same, once the shift is closed. */
export function RestLine({ rest }: { rest: Rest | null | undefined }) {
  const { t, tf } = useErpText();
  if (!rest) return null;
  const amount = <strong className="num">{moneyEGP(rest.amount)}</strong>;
  return (
    <p className="text-sm">
      {t("اتساب في الدرج")} <strong className="num">{moneyEGP(rest.left)}</strong>
      {D(rest.amount).gt(0) && (
        <> {t("والباقي")} {amount} {rest.to ? tf(rest.to === "person" ? "مع {name}" : "في {name}", { name: `\u2068${rest.name ?? "—"}\u2069` })
          : <span className="text-warning-ink">{t("ما اتقالش راح فين")}</span>}</>
      )}
    </p>
  );
}
