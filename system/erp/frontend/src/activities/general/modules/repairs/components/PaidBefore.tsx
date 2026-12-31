// What a customer paid before the shop had Mizan: writing it down, putting it right, and where it comes out of when it is given
// back, as no drawer or account here has it.
import { useCallback, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { DateField } from "@/components/app/date-field";
import { Button } from "@/components/kit/button";
import { DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { api as erp } from "@/lib/api";
import { today } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { AmountInput } from "@app/components/AmountInput";
import { useBranch } from "@app/components/AppShell";
import Choices from "@app/components/Choices";
import { type SourceKind, PaySourceSelect, sourceFields, useSources } from "@app/components/PaySourceSelect";
import { newLocalId } from "@app/lib/offline";
import { moneyText } from "@app/platform/site/money";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { HeldPayment, OutOf } from "../api";
import { heldOf, said, TOUCH, typedAmount } from "../ticketView";
import { Missing, type MoneyForm, Why } from "./Pay";

/** Nothing but their word says it was paid, so it takes what a customer's old balance takes. */
export const useWritesBefore = (): boolean => useAuth((s) => !!s.user?.is_manager || s.can("finance"));

/** Write it down, put it right, or take it off when it never was (`wrong`). */
export function BeforeForm({ wrong, ticket, bill, api, onSaved, onClose }: MoneyForm & { wrong: HeldPayment | null }) {
  const lang = useUILang();
  const { branchId } = useBranch();
  const can = useAuth((s) => s.can);
  const [request] = useState(newLocalId);
  const held = heldOf(bill);
  const [typed, setTyped] = useState(() => (wrong?.amount ?? "").replace(/\.00$/, ""));
  const [day, setDay] = useState(wrong?.paid_on ?? "");
  const [reason, setReason] = useState("");
  const [pressed, setPressed] = useState<"save" | "off" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const amount = typedAmount(typed);
  const money = (value: string) => moneyText(value, lang, ticket.price?.currency);
  const why = wrong && reason.trim().length < 3 ? "اكتب سبب التصحيح." : "";
  const missing = !amount ? "اكتب المبلغ الأول." : !day ? "اختار اليوم اللي دفع فيه." : why;
  const ask = (of: string) => pressed && (pressed === "off" ? why : missing) === of && of && <Missing>{of}</Missing>;
  // The same money may be on his account already, as his old balance.
  const known = useQuery({
    queryKey: ["repair-owed", ticket.customer_phone],
    queryFn: () => erp.get<{ customers: { id: string; name: string; balance: string }[] }>("/customers/known", { phone: ticket.customer_phone }),
    enabled: !wrong && can("customers"),
  });
  const owed = known.data?.customers.find((c) => Number(c.balance) < 0);

  const send = async (off: boolean) => {
    if (busy) return;
    if (off ? why : missing) return setPressed(off ? "off" : "save");
    setBusy(true);
    setError("");
    try {
      const done = wrong
        ? await api.correctBefore(ticket.id, wrong.id, { request_id: request, reason: reason.trim(), ...(off ? {} : { amount: amount!, paid_on: day }) })
        : await api.writeBefore(ticket.id, { request_id: request, amount: amount!, paid_on: day, warehouse_id: branchId });
      onSaved(done.bill, { text: off ? tf("اتشال {amount}.", { amount: money(wrong!.amount) }) : tf(wrong ? "اتصحّح وبقى {amount}." : "اتكتب {amount} مدفوع قبل ميزان.", { amount: money(amount!) }) });
      onClose();
    } catch (err) {
      setError(said(err, "مقدرناش نسجّل الفلوس. جرّب تاني."));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); void send(false); }} className="flex flex-col gap-4">
      <DialogHeader>
        <DialogTitle>{t("مدفوع قبل ميزان")}</DialogTitle>
        <DialogDescription className="text-start">{t("فلوس العميل دفعها قبل ما تشتغل على ميزان. بتتخصم من الفاتورة، ومش بتدخل الدرج ولا حساب النهارده.")}</DialogDescription>
      </DialogHeader>
      <div className="flex flex-col gap-1.5 text-sm">
        <label htmlFor="repair-before">{t("المبلغ")}</label>
        <AmountInput id="repair-before" className="pointer-coarse:h-11" autoComplete="off" dir="ltr" positive value={typed} onChange={setTyped}
          note={!wrong && held.left !== null && ticket.price && tf("الباقي من السعر {left}", { left: money(held.left) })} />
        {ask("اكتب المبلغ الأول.")}
      </div>
      <div className="flex flex-col gap-1.5 text-sm">
        <label htmlFor="repair-before-day">{t("اتدفعت يوم")}</label>
        <DateField id="repair-before-day" className="h-9 pointer-coarse:h-11" value={day} max={today(1)} onChange={setDay} />
        {ask("اختار اليوم اللي دفع فيه.")}
      </div>
      {!wrong && (owed
        ? <p role="status" className="m-0 text-sm text-warning-ink">{tf("{name} له {amount} في حسابه عندك. لو هي نفس الفلوس، ماتكتبهاش هنا تاني.", { name: `\u2068${owed.name}\u2069`, amount: money(owed.balance.replace("-", "")) })}</p>
        : <p className="m-0 text-xs text-muted-foreground">{t("لو كتبتها قبل كده في رصيد العميل القديم، ماتكتبهاش هنا تاني.")}</p>)}
      {wrong && <Why value={reason} onChange={setReason} example="مثال: كتبت 300 بدل 200" ask={ask("اكتب سبب التصحيح.")} />}
      {error && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
      <DialogFooter>
        {wrong
          ? <Button type="button" className={`${TOUCH} sm:me-auto`} variant="outline" disabled={busy} onClick={() => void send(true)}>{t("شيلها، ماكانش دافع")}</Button>
          : <Button type="button" className={TOUCH} variant="outline" onClick={onClose}>{t("إلغاء")}</Button>}
        <Button type="submit" className={TOUCH} disabled={busy}>{wrong ? t("احفظ التصحيح") : amount ? tf("اكتب {amount}", { amount: money(amount) }) : t("اكتبها")}</Button>
      </DialogFooter>
    </form>
  );
}

type Way = "drawer" | SourceKind;
const WAYS: { id: Way; name: string }[] = [{ id: "drawer", name: "درج الكاشير" }, { id: "cash", name: "خزنة" }, { id: "wallet", name: "محفظة" }, { id: "bank", name: "حساب بنكي" }];

/** Where it comes out of: nowhere until they say. `missing`: what is still to say. */
export function useOutOf() {
  const [way, setWay] = useState<Way | null>(null);
  const [from, choose] = useState("");
  const kind = way === "drawer" ? null : way;
  const sent: OutOf = { method: kind ?? "cash", ...sourceFields(from) };
  const pick = useCallback((next: Way | null) => { setWay(next); choose(""); }, []);
  return { way, kind, from, sent, missing: !way || (kind && !from) ? "اختار الفلوس هتطلع منين." : "", choose, pick };
}

export function OutOfWhere({ amount, branch, out, ask, onPick }: {
  /** As it is read. */ amount: string; branch: string | null | undefined; out: ReturnType<typeof useOutOf>; ask: boolean; onPick?: () => void;
}) {
  const { kind, from, choose } = out;
  const { values: accounts } = useSources(branch, kind ? [kind] : []);
  const only = kind && accounts?.length === 1 ? accounts[0] : "";
  useEffect(() => { if (only && !from) choose(only); }, [only, from, choose]);
  return (
    <div className="flex flex-col gap-2 text-sm">
      <span id="repair-out-of">{tf("{amount} مدفوعة قبل ميزان، فمش في درج ولا حساب هنا. تطلع منين؟", { amount })}</span>
      <Choices labelledBy="repair-out-of" picked={out.way} onPick={(way) => { if (way) { out.pick(way); onPick?.(); } }} options={WAYS.map((w) => ({ id: w.id, name: t(w.name) }))} />
      {kind && (accounts?.length === 0 ? <p className="m-0 text-muted-foreground">{t("مفيش منها عندك لسه. اختار مكان تاني.")}</p> : (
        <>
          <label className="sr-only" htmlFor="repair-out-of-account">{t(WAYS.find((w) => w.id === kind)!.name)}</label>
          <PaySourceSelect id="repair-out-of-account" branch={branch} className="h-11" kinds={[kind]} value={from} onChange={(next) => { choose(next); onPick?.(); }} emptyLabel={t("اختار")} />
        </>
      ))}
      {ask && out.missing && <Missing>{out.missing}</Missing>}
    </div>
  );
}
