// Closing a month closes every earlier one with it: which ones, said before it is done. So is what was received by then and
// has no price yet (`unpriced` deliveries).
import { ConfirmDialog } from "@/components/ui";
import { deliveries } from "@app/lib/deliveries";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { monthLabel } from "@app/lib/months";

addErpStrings({
  "إقفال {month}": "Close {month}",
  "هيقفل كمان: {months}.": "This also closes: {months}.",
  "من {first} لحد {last}": "{first} to {last}",
  "بعد الإقفال مفيش حركة هتتسجل بتاريخ {month} أو قبله، لحد ما يتفتح تاني.": "Once closed, nothing can be recorded in {month} or before it until it is reopened.",
  "إقفال": "Close",
  "لحد آخر الشهر ده فيه بضاعة سعرها لسه مش معروف: {deliveries}. ده مش بيوقف الإقفال، والسعر لما يتكتب بيتسجل بتاريخ يومها.": "Goods received by the end of this month still have no price: {deliveries}. That doesn’t stop you closing it, and a price typed later is recorded on that day.",
});

/** `rows`: the months as the server lists them; `month`: the one to close, or null. */
export function CloseMonth({ month, rows, onClose, onConfirm }: {
  month: string | null;
  rows: { month: string; closes_with: string[]; unpriced?: number }[];
  onClose: () => void;
  onConfirm: () => void;
}) {
  const { t, tf, locale } = useErpText();
  const unpriced = rows.find((r) => r.month === month)?.unpriced ?? 0;
  const name = (m: string) => monthLabel(m, locale);
  const others = (rows.find((r) => r.month === month)?.closes_with ?? []).map(name);
  const months = others.length > 4 ? tf("من {first} لحد {last}", { first: others[0], last: others.at(-1)! }) : others.join(locale === "en" ? ", " : "، ");
  return (
    <ConfirmDialog open={!!month} onClose={onClose} onConfirm={onConfirm} title={tf("إقفال {month}", { month: month ? name(month) : "" })} confirmLabel={t("إقفال")}
                   message={[others.length > 0 && tf("هيقفل كمان: {months}.", { months }),
                     unpriced > 0 && tf("لحد آخر الشهر ده فيه بضاعة سعرها لسه مش معروف: {deliveries}. ده مش بيوقف الإقفال، والسعر لما يتكتب بيتسجل بتاريخ يومها.", { deliveries: deliveries(unpriced, { t, tf }) }),
                     tf("بعد الإقفال مفيش حركة هتتسجل بتاريخ {month} أو قبله، لحد ما يتفتح تاني.", { month: month ? name(month) : "" })].filter(Boolean).join(" ")} />
  );
}
