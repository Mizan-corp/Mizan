// How a ticket's money is paid, for its invoice and for a deposit before it, and the account it goes into.
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { api as erp } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import Choices from "@app/components/Choices";
import { type SourceKind, PaySourceSelect, sourceFields } from "@app/components/PaySourceSelect";
import { shiftHere } from "@app/lib/saleSync";
import { useTenantNav } from "@app/lib/tenant";
import { t } from "@app/platform/site/simple/simpleStrings";
import type { PayMethod } from "../api";
import { TOUCH } from "../ticketView";

export const PAID_BY: Record<PayMethod | "held", string> = {
  cash: "كاش", wallet: "محفظة", bank: "تحويل بنكي", card: "كارت", credit: "على الحساب", held: "مدفوع قبل كده",
};
export const NO_SHIFT = "مفيش وردية مفتوحة ليك في الفرع ده.";

/** What to show of a refusal: one about the shift has its own line, with the way to open one. */
export const shiftOr = (why: string): string => (/وردي|shift/i.test(why) ? NO_SHIFT : why);

/** No open shift in this branch: known before they press, for who may see their own. */
export function useNoShift(branch: string | null | undefined, wanted: boolean): boolean {
  const can = useAuth((s) => s.can);
  const shift = useQuery({ queryKey: ["shift", "topbar", branch], queryFn: () => shiftHere(branch!), enabled: wanted && !!branch && can("shifts|shifts:own") });
  return wanted && shift.isSuccess && !shift.data;
}

/** What account a way of paying goes into. Cash is in the drawer, and what is on account is nowhere yet. */
const INTO: Partial<Record<PayMethod, SourceKind>> = { wallet: "wallet", bank: "bank", card: "bank" };
type Account = { id: string; name: string; safe_type?: string };

/** The way of paying that is picked, with its account: chosen, or the only one there is. `missing`: what is still to say. */
export function usePay(first: PayMethod = "cash", account = "") {
  const [method, setMethod] = useState(first);
  const [chosen, setChosen] = useState(account);
  const kind = INTO[method];
  const wallets = useQuery({ queryKey: ["wallets"], queryFn: () => erp.get<Account[]>("/wallets"), enabled: kind === "wallet" });
  const safes = useQuery({ queryKey: ["safes"], queryFn: () => erp.get<Account[]>("/safes"), enabled: kind === "bank" });
  const accounts = kind === "wallet" ? wallets.data?.map((w) => `wallet:${w.id}`)
    : kind === "bank" ? safes.data?.filter((s) => s.safe_type === "bank").map((s) => `safe:${s.id}`) : undefined;
  const into = !kind ? "" : chosen || (accounts?.length === 1 ? accounts[0] : "");
  const missing = !kind || into ? ""
    : kind === "wallet" ? "اختار المحفظة الأول."
    : method === "card" ? (accounts?.length === 0 ? "الكارت محتاج حساب بنكي ينزل عليه." : "اختار الحساب اللي الكارت بينزل عليه.")
    // A shop that wrote down no bank account still takes a transfer.
    : accounts?.length === 0 || safes.isError ? "" : "اختار الحساب اللي الفلوس اتحولت عليه.";
  return {
    method, kind, into, missing, none: accounts?.length === 0, sent: { method, ...sourceFields(into) },
    pick: (next: PayMethod) => { setMethod(next); setChosen(""); }, choose: setChosen,
  };
}

export function PayBy({ methods, pay, onPick }: { methods: PayMethod[]; pay: ReturnType<typeof usePay>; onPick?: () => void }) {
  const wallet = pay.kind === "wallet";
  return (
    <>
      <span id="repair-pay">{t("الدفع")}</span>
      <Choices labelledBy="repair-pay" picked={pay.method} onPick={(m) => { if (m) { pay.pick(m); onPick?.(); } }} options={methods.map((id) => ({ id, name: t(PAID_BY[id]) }))} />
      {pay.kind && (pay.none ? (
        (wallet || pay.method === "card") && <p className="m-0 text-muted-foreground">{t(wallet ? "مفيش محافظ لسه. ضيفها من «الخزائن»." : "مفيش حساب بنكي لسه. ضيفه من «الخزائن».")}</p>
      ) : (
        <>
          <label htmlFor="repair-pay-account">{t(wallet ? "المحفظة" : "الحساب البنكي")}</label>
          <PaySourceSelect id="repair-pay-account" className="h-11" kinds={[pay.kind]} value={pay.into} onChange={(into) => { pay.choose(into); onPick?.(); }}
            emptyLabel={t(wallet ? "اختار المحفظة" : "اختار الحساب")} />
        </>
      ))}
    </>
  );
}

/** `refused`: the server said it, so it is read out. */
export function NoShift({ refused }: { refused: boolean }) {
  const can = useAuth((s) => s.can);
  const { tenantTo } = useTenantNav();
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-muted/60 p-3 text-sm">
      <span role={refused ? "alert" : undefined} className={refused ? "text-destructive-ink" : undefined}>{t(NO_SHIFT)}</span>
      {can("shifts|shifts:own") && <Button className={TOUCH} variant="outline" nativeButton={false} render={<Link to={tenantTo("/shifts")} />}>{t("افتح وردية")}</Button>}
    </div>
  );
}
