import { moneyEGP } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import type { PaidBy } from "../alreadyRecorded";
import { itemCount } from "../lib";
import "../posStrings";

const WAY: Record<string, string> = { cash: "كاش", wallet: "محفظة", bank: "تحويل بنكي", card: "كارت", cheque: "شيك", credit: "على الحساب" };

/** The sale was recorded the first time it was confirmed, and not as it was confirmed now: what is in it, and what to do. */
export function AlreadyRecorded({ number, items, paid, customer, missing, wallet }: {
  number: string; items: number; paid: PaidBy[]; customer: string | null; missing: string[]; /** The name of a wallet, or of a bank account. */
  wallet: (id: string) => string | undefined;
}) {
  const { t, tf } = useErpText();
  const how = (p: PaidBy) => p.method === "credit" && customer ? tf("على حساب {name}", { name: customer })
    : wallet(p.wallet_id ?? p.safe_id ?? "") || t(WAY[p.method] ?? p.method);
  return (
    <div role="alert" className="space-y-3 text-start">
      <div className="rounded-xl border border-warning/40 bg-warning/10 p-4">
        <p className="flex flex-wrap items-baseline justify-between gap-x-3">
          <bdi dir="ltr" className="num font-mono text-2xl font-black">{number}</bdi>
          <span className="text-sm text-muted-foreground">{itemCount(items, tf)}</span>
        </p>
        <ul className="mt-2 space-y-1">
          {paid.map((p) => (
            <li key={`${p.method}${p.wallet_id ?? p.safe_id ?? ""}`} className="flex justify-between gap-3 font-bold"><bdi>{how(p)}</bdi><span>{moneyEGP(p.amount)}</span></li>
          ))}
        </ul>
      </div>
      <p className="text-muted-foreground">{t("رقمها ما ظهرش أول مرة. اللي أكّدته دلوقتي ما اتسجّلش.")}</p>
      {missing.length > 0 && <p>{tf("مش فيها: {names}. سجّل ده في فاتورة جديدة.", { names: missing.join(t("، ")) })}</p>}
      <p>{t(missing.length ? "لو الدفع كان غير كده، اعملها مرتجع وسجّلها من جديد." : "لو الدفع أو الأصناف غير كده، اعملها مرتجع وسجّلها من جديد.")}</p>
    </div>
  );
}
