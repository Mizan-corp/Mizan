// «فيه أرصدة على حسابات موقوفة»: a list may hide stopped customers or suppliers, but their open
// balances stay in the totals, and this line says so and opens them.
import { AlertTriangle } from "lucide-react";
import { moneyEGP } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";

export function InactiveBalancesNotice({ count, total, noun, showing, onShow, onClear }: {
  count: number;
  total: string | number;
  /** "عميل" / "مورد" */
  noun: "عميل" | "مورد";
  /** The list is filtered to them now. */
  showing: boolean;
  onShow: () => void;
  onClear: () => void;
}) {
  const { en } = useErpText();
  if (!count && !showing) return null;
  const nounEn = `${noun === "عميل" ? "customer" : "supplier"}${count === 1 ? "" : "s"}`;
  return (
    <div role="status" className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/40 bg-amber-500/5 px-4 py-2.5 text-xs dark:bg-amber-500/10">
      <span className="flex items-center gap-2 text-amber-800 dark:text-amber-300">
        <AlertTriangle className="size-4 shrink-0" aria-hidden />
        {showing
          ? <span>{en ? "Showing only stopped accounts with a balance" : "بتعرض الحسابات الموقوفة اللي عليها أرصدة بس"}</span>
          : en
          ? <span><span className="num font-bold">{count}</span> stopped {nounEn} with balances of <span className="num font-bold">{moneyEGP(total)}</span>, counted in the totals</span>
          : <span>فيه أرصدة على حسابات موقوفة: <span className="num font-bold">{count}</span> {noun} بإجمالي <span className="num font-bold">{moneyEGP(total)}</span> — داخلة في الإجماليات</span>}
      </span>
      <button type="button" className="font-semibold text-primary underline" onClick={showing ? onClear : onShow}>
        {showing ? (en ? "Back to all" : "رجوع للكل") : en ? "Show them" : "اعرضهم"}
      </button>
    </div>
  );
}
