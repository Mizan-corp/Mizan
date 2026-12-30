import { D, moneyEGP } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import "../posStrings";

export interface Owed { name: string; name_en: string; total: string }

/** Before the drawer is counted: what was served in this branch and isn't paid. It says so, and stops nobody from closing. */
export function StillOwed({ owed }: { owed: Owed[] | undefined }) {
  const { t, named } = useErpText();
  if (!owed?.length) return null;
  return (
    <section role="status" className="rounded-xl border border-warning/40 bg-warning/10 p-3 text-sm">
      <h3 className="flex justify-between gap-3 font-bold text-warning-ink"><span>{t("لسه ما اتدفعش")}</span><span className="num">{moneyEGP(owed.reduce((s, x) => s.plus(D(x.total)), D(0)))}</span></h3>
      <ul className="mt-1.5 max-h-40 space-y-1 overflow-y-auto">
        {owed.map((x) => <li key={x.name} className="flex justify-between gap-3"><bdi>{named(x.name, x.name_en)}</bdi><span className="num font-semibold">{moneyEGP(x.total)}</span></li>)}
      </ul>
    </section>
  );
}
