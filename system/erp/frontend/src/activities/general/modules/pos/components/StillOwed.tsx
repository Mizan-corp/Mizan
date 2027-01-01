import { D, moneyEGP } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import "../posStrings";

/** `to_them`: they paid more than it comes to now, so it is the shop that owes. */
export interface Owed { name: string; name_en: string; total: string; to_them?: boolean }

/** Before the drawer is counted: what was served in this branch and isn't paid. It says so, and stops nobody from closing. */
export function StillOwed({ owed }: { owed: Owed[] | undefined }) {
  const { t } = useErpText();
  if (!owed?.length) return null;
  return (
    <>
      <Box title={t("لسه ما اتدفعش")} owed={owed.filter((x) => !x.to_them)} />
      <Box title={t("فلوس ليهم لسه ما رجعتش")} owed={owed.filter((x) => x.to_them)} />
    </>
  );
}

function Box({ title, owed }: { title: string; owed: Owed[] }) {
  const { named } = useErpText();
  if (!owed.length) return null;
  return (
    <section role="status" className="rounded-xl border border-warning/40 bg-warning/10 p-3 text-sm">
      <h3 className="flex justify-between gap-3 font-bold text-warning-ink"><span>{title}</span><span className="num">{moneyEGP(owed.reduce((s, x) => s.plus(D(x.total)), D(0)))}</span></h3>
      <ul className="mt-1.5 max-h-40 space-y-1 overflow-y-auto">
        {owed.map((x) => <li key={x.name} className="flex justify-between gap-3"><bdi>{named(x.name, x.name_en)}</bdi><span className="num font-semibold">{moneyEGP(x.total)}</span></li>)}
      </ul>
    </section>
  );
}
