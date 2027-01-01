// Money taken for a ticket before its invoice: what is held, taking it, putting it right and giving it back.
import { useState } from "react";
import { RowMenu } from "@/components/app/list";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { DropdownMenuGroup, DropdownMenuItem } from "@/components/kit/dropdown-menu";
import { date } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { AmountInput } from "@app/components/AmountInput";
import { useBranch } from "@app/components/AppShell";
import { writeWhen } from "@app/framework/stages";
import { printDocument } from "@app/lib/documents";
import { newLocalId } from "@app/lib/offline";
import { moneyText } from "@app/platform/site/money";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { DepositDraft, HeldPayment, PayMethod, Ticket, TicketBill } from "../api";
import { beforeIn, forInspection, heldOf, said, takeWord, TOUCH, TOUCH_LINK, typedAmount } from "../ticketView";
import { BeforeForm, OutOfWhere, useOutOf, useWritesBefore } from "./PaidBefore";
import { Missing, type MoneyForm, NO_SHIFT, NoShift, PAID_BY, PayBy, shiftOr, useNoShift, usePay, Why } from "./Pay";

const METHODS: PayMethod[] = ["cash", "wallet", "bank", "card"];
export type DepositWindow = { kind: "take" | "before" | "back" } | { kind: "correct"; payment: HeldPayment };

const printReceipt = (payment: string, lang: "ar" | "en") => void printDocument(`/sales/held/${payment}/receipt`, { lang });

/** What is held for the ticket now, and what is left of its price. Nothing once an invoice used all of it. */
export function Held({ ticket, bill, takes, onOpen }: { ticket: Ticket; bill: TicketBill; /** This person takes money. */ takes: boolean; onOpen: (window: DepositWindow) => void }) {
  const lang = useUILang();
  const me = useAuth((s) => s.user?.id);
  const writesBefore = useWritesBefore();
  const held = heldOf(bill);
  const payments = held.payments.filter((p) => Number(p.left) > 0);
  const money = (amount: string) => moneyText(amount, lang, ticket.price?.currency);
  if (payments.length === 0) return null;
  // Giving back is rare while the invoice is still to come, and the only thing left to do once it isn't.
  const theirs = ticket.cancelled || !!bill.invoice;
  return (
    <section aria-label={t("مدفوع قبل الفاتورة")} className="flex flex-col gap-2 border-t border-border/60 pt-3">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <h3 className="m-0 text-sm font-medium">{t("مدفوع قبل الفاتورة")}{payments.length > 1 && <> · <bdi>{money(held.total)}</bdi></>}</h3>
        {takes && !theirs && (
          <button type="button" className={`text-xs text-muted-foreground underline underline-offset-4 ${TOUCH_LINK}`} onClick={() => onOpen({ kind: "back" })}>{t("رجّع فلوس للعميل")}</button>
        )}
      </div>
      <ul className="m-0 flex list-none flex-col gap-1 p-0">
        {payments.map((p) => (
          <li key={p.id} className="flex min-h-11 items-center justify-between gap-3">
            <span className="flex min-w-0 flex-col">
              <bdi className="font-medium">{money(p.left)}</bdi>
              <span className="text-xs text-muted-foreground">
                {p.left !== p.amount && <>{tf("من {amount}", { amount: money(p.amount) })} · </>}
                {t(PAID_BY[p.method])}{p.place && <> <bdi>{p.place}</bdi></>} · {p.paid_on ? date(p.paid_on) : writeWhen(p.at, lang, "short")}
                {p.by && <> · {p.paid_on ? tf("كتبها {name}", { name: `\u2068${p.by}\u2069` }) : <bdi>{p.by}</bdi>}</>}
              </span>
            </span>
            <RowMenu label={tf("إجراءات {name}", { name: money(p.left) })}>
              <DropdownMenuGroup>
                <DropdownMenuItem onClick={() => printReceipt(p.id, lang)}>{t("اطبع الإيصال")}</DropdownMenuItem>
                {takes && (p.paid_on ? writesBefore : p.by_id === me) && p.left === p.amount && (
                  <DropdownMenuItem onClick={() => onOpen({ kind: "correct", payment: p })}>{t(p.paid_on ? "صحّح المبلغ أو اليوم" : "صحّح المبلغ أو طريقة الدفع")}</DropdownMenuItem>
                )}
              </DropdownMenuGroup>
            </RowMenu>
          </li>
        ))}
      </ul>
      {/* On a cancelled ticket nobody owes the rest of its price. */}
      {theirs ? null : held.over ? <p className="m-0 text-warning-ink">{tf("السعر بقى أقل من المدفوع. هيبقى للعميل {amount}.", { amount: money(held.over) })}</p>
        : held.left !== null && (
          <div className="flex items-center justify-between gap-3 font-semibold"><span>{t("الباقي على العميل")}</span><bdi>{money(held.left)}</bdi></div>
        )}
      {ticket.cancelled && <p className="m-0 text-warning-ink">{t("التذكرة اتلغت والفلوس دي لسه للعميل.")}</p>}
      {takes && theirs && <Button type="button" className={`${TOUCH} self-start`} variant="outline" onClick={() => onOpen({ kind: "back" })}>{t("رجّع فلوس للعميل")}</Button>}
    </section>
  );
}

export default function DepositDialog({ window, ...rest }: MoneyForm & { window: DepositWindow | null }) {
  const lang = useUILang();
  const wrong = window?.kind === "correct" ? window.payment : null;
  return (
    <Dialog open={!!window} onOpenChange={(next) => !next && rest.onClose()}>
      <DialogContent dir={lang === "en" ? "ltr" : "rtl"} className="text-start sm:max-w-md">
        {window && (window.kind === "back" ? <BackForm {...rest} /> : window.kind === "before" || wrong?.paid_on ? <BeforeForm wrong={wrong} {...rest} />
          : <TakeForm wrong={wrong} {...rest} />)}
      </DialogContent>
    </Dialog>
  );
}

/** Take money, or put right what was taken (`wrong`). */
function TakeForm({ wrong, ticket, bill, api, onSaved, onClose }: MoneyForm & { wrong: HeldPayment | null }) {
  const lang = useUILang();
  const { branchId } = useBranch();
  const [request] = useState(newLocalId);
  const held = heldOf(bill);
  const inspection = forInspection(ticket.price);
  // An inspection is paid whole, so its amount is written already; how much of a repair is paid now is asked.
  const [typed, setTyped] = useState(() => (wrong ? wrong.amount : inspection && held.left ? held.left : "").replace(/\.00$/, ""));
  const pay = usePay(branchId, wrong?.method as PayMethod | undefined, wrong?.safe_id ? `safe:${wrong.safe_id}` : "");
  const [reason, setReason] = useState("");
  const [pressed, setPressed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const noShift = useNoShift(branchId, !wrong) || error === NO_SHIFT;
  const amount = typedAmount(typed);
  const money = (value: string) => moneyText(value, lang, ticket.price?.currency);
  const missing = !amount ? "اكتب المبلغ الأول." : pay.missing || (wrong && reason.trim().length < 3 ? "اكتب سبب التصحيح." : "");
  const ask = pressed && missing && <Missing>{missing}</Missing>; // under the field it speaks of

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    if (missing) return setPressed(true);
    setBusy(true);
    setError("");
    const paid = { request_id: request, amount: amount!, ...pay.sent, method: pay.method as DepositDraft["method"] };
    try {
      const done = wrong ? await api.correctDeposit(ticket.id, wrong.id, { ...paid, reason: reason.trim() }) : await api.takeDeposit(ticket.id, { ...paid, warehouse_id: branchId });
      onSaved(done.bill, { text: tf(wrong ? "اتصحّح وبقى {amount}." : "استلمت {amount}.", { amount: money(amount!) }), print: done.payment_id });
      onClose();
    } catch (err) {
      const why = said(err, "مقدرناش نسجّل الفلوس. جرّب تاني.");
      setError(wrong ? why : shiftOr(why)); // a correction speaks of the shift that took it, not of one to open
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={save} className="flex flex-col gap-4">
      <DialogHeader>
        <DialogTitle>{t(wrong ? "صحّح المقدم" : takeWord(ticket.price))}</DialogTitle>
        <DialogDescription className="text-start">
          {t(wrong ? "المبلغ الغلط بيفضل متسجّل في الوردية إنه اتصحّح." : inspection ? "فلوس الكشف، من غير فاتورة دلوقتي. بتتخصم لوحدها من الفاتورة في الآخر." : "من غير فاتورة دلوقتي. بيتخصم لوحده من الفاتورة في الآخر.")}
        </DialogDescription>
      </DialogHeader>
      <div className="flex flex-col gap-1.5 text-sm">
        <label htmlFor="repair-deposit">{t("المبلغ")}</label>
        <AmountInput id="repair-deposit" className="pointer-coarse:h-11" autoComplete="off" dir="ltr" positive value={typed} onChange={setTyped}
          note={!wrong && held.left !== null && ticket.price && tf("الباقي من السعر {left}", { left: money(held.left) })} />
        {!amount && ask}
      </div>
      <div className="flex flex-col gap-2 text-sm">
        <PayBy methods={METHODS} pay={pay} onPick={() => setError("")} />
        {amount && pay.missing && ask}
      </div>
      {wrong && <Why value={reason} onChange={setReason} example="مثال: كتبت 300 بدل 200" ask={amount && !pay.missing && ask} />}
      {error && error !== NO_SHIFT && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
      {noShift && <NoShift refused={error === NO_SHIFT} />}
      <DialogFooter>
        <Button type="button" className={TOUCH} variant="outline" onClick={onClose}>{t("إلغاء")}</Button>
        <Button type="submit" className={TOUCH} disabled={busy}>{wrong ? t("احفظ التصحيح") : amount ? tf("استلم {amount}", { amount: money(amount) }) : t(takeWord(ticket.price))}</Button>
      </DialogFooter>
    </form>
  );
}

function BackForm({ ticket, bill, api, onSaved, onClose }: MoneyForm) {
  const lang = useUILang();
  const { branchId } = useBranch();
  const [request] = useState(newLocalId);
  const held = heldOf(bill);
  const [typed, setTyped] = useState(() => (held.over ?? held.total).replace(/\.00$/, ""));
  const [reason, setReason] = useState("");
  const [pressed, setPressed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const amount = typedAmount(typed);
  const money = (value: string) => moneyText(value, lang, ticket.price?.currency);
  const more = !!amount && Number(amount) > Number(held.total);
  const old = amount && !more ? beforeIn(held, amount) : null, out = useOutOf();
  const missing = !amount ? "اكتب المبلغ الأول." : more ? "" : (old && out.missing) || (reason.trim().length < 3 ? "اكتب السبب عشان ترجّعها." : "");
  const ask = pressed && missing && <Missing>{missing}</Missing>;
  const ways = [...new Set(held.payments.filter((p) => Number(p.left) > 0 && !p.paid_on).map((p) => t(PAID_BY[p.method])))].join(lang === "en" ? ", " : "، ");

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || more) return;
    if (missing) return setPressed(true);
    setBusy(true);
    setError("");
    try {
      onSaved(await api.giveBack(ticket.id, { request_id: request, amount: amount!, ...(old && { before_from: out.sent }), warehouse_id: branchId, reason: reason.trim() }), { text: tf("رجّعت {amount} للعميل.", { amount: money(amount!) }) });
      onClose();
    } catch (err) {
      setError(shiftOr(said(err, "مقدرناش نرجّع الفلوس. جرّب تاني.")));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={save} className="flex flex-col gap-4">
      <DialogHeader>
        <DialogTitle>{t("رجّع فلوس للعميل")}</DialogTitle>
        <DialogDescription className="text-start">{ways ? tf(held.payments.some((p) => p.paid_on && Number(p.left) > 0) ? "مدفوع قبل الفاتورة {amount}. اللي اتاخد هنا بيرجع بنفس طريقته ({ways})."
          : "مدفوع قبل الفاتورة {amount}. بترجع بنفس الطريقة اللي اتدفعت بيها ({ways}).", { amount: money(held.total), ways })
          : tf("مدفوع قبل الفاتورة {amount}.", { amount: money(held.total) })}</DialogDescription>
      </DialogHeader>
      <div className="flex flex-col gap-1.5 text-sm">
        <label htmlFor="repair-back">{t("المبلغ")}</label>
        <AmountInput id="repair-back" className="pointer-coarse:h-11" autoComplete="off" dir="ltr" positive value={typed} onChange={setTyped} aria-invalid={more} />
        {more && <p role="alert" className="m-0 text-xs text-destructive-ink">{tf("المدفوع {amount} بس.", { amount: money(held.total) })}</p>}
        {!amount && ask}
      </div>
      {old && <OutOfWhere amount={money(old)} branch={branchId} out={out} ask={pressed} onPick={() => setError("")} />}
      <Why value={reason} onChange={setReason} example="مثال: العميل غيّر رأيه" ask={amount && !(old && out.missing) && ask} />
      {error && error !== NO_SHIFT && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
      {error === NO_SHIFT && <NoShift refused />}
      <DialogFooter>
        <Button type="button" className={TOUCH} variant="outline" onClick={onClose}>{t("إلغاء")}</Button>
        <Button type="submit" className={TOUCH} disabled={busy || more}>{amount && !more ? tf("رجّع {amount}", { amount: money(amount) }) : t("رجّع فلوس للعميل")}</Button>
      </DialogFooter>
    </form>
  );
}
