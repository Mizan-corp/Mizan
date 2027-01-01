import { moneyEGP } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import type { Before, PaidBy } from "@app/lib/alreadyRecorded";
import { itemCount } from "../lib";
import "../posStrings";

const WAY: Record<string, string> = { cash: "كاش", wallet: "محفظة", bank: "تحويل بنكي", card: "كارت", cheque: "شيك", credit: "على الحساب" };

/** How one part of a sale was paid. `wallet`: the name of a wallet, or of a bank account, when the answer has none. */
export function useWay(wallet?: (id: string) => string | undefined) {
  const { t, tf } = useErpText();
  return (p: PaidBy, customer: string | null) => p.method === "credit" && customer ? tf("على حساب {name}", { name: customer })
    : p.name || wallet?.(p.wallet_id ?? p.safe_id ?? "") || t(WAY[p.method] ?? p.method);
}

/** What became of a sale before the till had its answer. */
export function Gone({ gone, returned }: Pick<Before, "gone" | "returned">) {
  const { t, tf } = useErpText();
  return <p className="font-bold">{gone === "cancelled" ? t("الفاتورة دي اتلغت بعد ما اتسجّلت. لو العميل هياخد الحاجة، سجّلها في فاتورة جديدة.")
    : tf("اترجع منها {amount} بعد ما اتسجّلت. لو العميل هياخد اللي رجع، سجّله في فاتورة جديدة.", { amount: moneyEGP(returned ?? "0") })}</p>;
}

/** A sale that waited on the device and turned out to be recorded already, not as it waited: how it was paid, and how it was kept
 * here for `customer`. */
export function KeptOtherwise({ before, kept, customer }: { before: Before; kept: PaidBy[]; customer: string | null }) {
  const { t, tf } = useErpText();
  const way = useWay(), others = before.customer !== customer;
  const how = (paid: PaidBy[], who: string | null) => paid.map((p) => `\u2068${way(p, who)}\u2069 ${moneyEGP(p.amount)}`).join(t("، "))
    + (others && who && !paid.some((p) => p.method === "credit") ? ` · \u2068${who}\u2069` : "");
  const was = how(before.paid, before.customer), here = how(kept, customer);
  return (
    <div className="space-y-1 text-start">
      <p className="font-bold">{tf("اتسجّلت قبل كده مدفوعة: {how}.", { how: was })}</p>
      {here !== was && <p>{tf("اللي كان محفوظ هنا: {how}. ده ما اتسجّلش.", { how: here })}</p>}
      {before.gone ? <Gone {...before} /> : <p>{t("لو الدفع كان غير كده، اعملها مرتجع وسجّلها من جديد.")}</p>}
    </div>
  );
}

/** The sale was recorded the first time it was confirmed, and not as it was confirmed now: what is in it, and what to do. */
export function AlreadyRecorded({ number, items, paid, customer, missing, gone, returned, wallet }: {
  number: string; items: number; paid: PaidBy[]; customer: string | null; missing: string[]; gone?: "cancelled" | "returned"; returned?: string; /** The name of a wallet, or of a bank account. */
  wallet: (id: string) => string | undefined;
}) {
  const { t, tf } = useErpText();
  const how = useWay(wallet);
  return (
    <div role="alert" className="space-y-3 text-start">
      <div className="rounded-xl border border-warning/40 bg-warning/10 p-4">
        <p className="flex flex-wrap items-baseline justify-between gap-x-3">
          <bdi dir="ltr" className="num font-mono text-2xl font-black">{number}</bdi>
          <span className="text-sm text-muted-foreground">{itemCount(items, tf)}</span>
        </p>
        <ul className="mt-2 space-y-1">
          {paid.map((p) => (
            <li key={`${p.method}${p.wallet_id ?? p.safe_id ?? ""}`} className="flex justify-between gap-3 font-bold"><bdi>{how(p, customer)}</bdi><span>{moneyEGP(p.amount)}</span></li>
          ))}
        </ul>
      </div>
      <p className="text-muted-foreground">{t("رقمها ما ظهرش أول مرة. اللي أكّدته دلوقتي ما اتسجّلش.")}</p>
      {gone && <Gone gone={gone} returned={returned} />}
      {missing.length > 0 && <p>{tf("مش فيها: {names}. سجّل ده في فاتورة جديدة.", { names: missing.join(t("، ")) })}</p>}
      {!gone && <p>{t(missing.length ? "لو الدفع كان غير كده، اعملها مرتجع وسجّلها من جديد." : "لو الدفع أو الأصناف غير كده، اعملها مرتجع وسجّلها من جديد.")}</p>}
    </div>
  );
}
