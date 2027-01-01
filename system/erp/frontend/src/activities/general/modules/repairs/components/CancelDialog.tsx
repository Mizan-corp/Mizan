import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Textarea } from "@/components/kit/textarea";
import { useAuth } from "@/stores/auth";
import { useBranch } from "@app/components/AppShell";
import { newLocalId } from "@app/lib/offline";
import { moneyText } from "@app/platform/site/money";
import type { Stage } from "@app/framework/stages";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { type BilledResult, RepairsError, type RepairsClient, type Ticket, type TicketBill } from "../api";
import type { FieldDef } from "@app/lib/workspace";
import { beforeIn, handOver, heldOf, said, settle, TOUCH } from "../ticketView";
import { OutOfWhere, useOutOf } from "./PaidBefore";
import { NO_SHIFT, NoShift, shiftOr } from "./Pay";
import { WipedNow } from "./Private";

type Choice = "invoice" | "back" | "later";

/** Cancel a ticket, with an optional reason for the team. It stays in the list. Open while `ticket` is set. Money held for
 * it is asked about first: an inspection that was done is billed instead, or the money goes back now, or the customer
 * hasn't collected it yet. `onInspection` gets the invoice made here, or goes to the invoice's window when it has more to ask. */
export default function CancelDialog({ ticket, stages, fields = [], api, onSaved, onClose, onInspection }: {
  ticket: Ticket | null; stages: Stage[]; fields?: FieldDef[]; api: RepairsClient; onSaved: (ticket: Ticket) => void; onClose: () => void; onInspection?: (ticket: Ticket, done?: BilledResult) => void;
}) {
  const lang = useUILang();
  const can = useAuth((s) => s.can);
  const { branchId } = useBranch();
  const [cancelReason, setCancelReason] = useState("");
  const [cancelBusy, setCancelBusy] = useState(false);
  const [cancelError, setCancelError] = useState("");
  const [pressed, setPressed] = useState(false);
  const outOf = useOutOf(), { pick } = outOf;
  const [bill, setBill] = useState<TicketBill | null>(null);
  const [choice, setChoice] = useState<Choice | null>(null);
  const [request, setRequest] = useState(newLocalId);
  const title = useRef<HTMLHeadingElement>(null);
  const question = useRef<HTMLFieldSetElement | null>(null);
  // The money is what has to be answered here, not the optional reason under it: it takes the focus when it appears, before
  // the window's own first focus or after it.
  const asking = useCallback((el: HTMLFieldSetElement | null) => {
    question.current = el;
    el?.focus();
  }, []);
  const id = ticket?.id;
  // A ticket with nothing of parts, money or invoice has no bill to read: then there is nothing to ask.
  const read = useCallback((ticketId: string) => api.bill(ticketId).then(setBill).catch(() => setBill(null)), [api]);
  useEffect(() => {
    if (!id) return;
    setCancelReason("");
    setCancelError("");
    setPressed(false);
    pick(null);
    setBill(null);
    setChoice(null);
    setRequest(newLocalId());
    void read(id);
  }, [id, read, pick]);

  const held = bill ? heldOf(bill).total : "0";
  const asks = Number(held) > 0;
  const money = (amount: string) => moneyText(amount, lang, ticket?.price?.currency);
  const agreed = bill?.agreed_inspection;
  const someHere = !!bill && heldOf(bill).payments.some((p) => !p.paid_on && Number(p.left) > 0);
  const choices: { id: Choice; name: string; hint: string }[] = !asks ? [] : [
    ...(agreed && onInspection && can("repairs:bill") ? [{ id: "invoice" as const, name: t("الكشف اتعمل: اعمل فاتورته"),
      hint: tf("فاتورة بـ {amount} تتخصم من المدفوع، والجهاز يتسلّم. التذكرة مش بتتلغي.", { amount: money(agreed.amount) }) }] : []),
    ...(can("repairs:bill") ? [{ id: "back" as const, name: tf("رجّع {amount} للعميل دلوقتي", { amount: money(held) }), hint: someHere ? t("بنفس الطريقة اللي اتدفعت بيها.") : "" }] : []),
    { id: "later", name: t("العميل لسه ما استلمهاش"), hint: t("الفلوس بتفضل محفوظة له على التذكرة، وفي قايمة الفلوس المحفوظة في المبيعات.") },
  ];

  // What they paid is exactly the inspection's price: nothing is left to ask, so its invoice and the handover are one press.
  const due = agreed ? settle(agreed.amount, held) : null;
  const over = ticket && due && !due.over && Number(due.left) === 0 ? handOver(ticket, stages, [], true) : null;

  const old = bill && choice === "back" ? beforeIn(heldOf(bill), held) : null;

  const submitCancel = async () => {
    if (!ticket || cancelBusy || (asks && !choice)) return;
    if (old && outOf.missing) return setPressed(true);
    if (choice === "invoice" && !over) return onInspection?.(ticket);
    setCancelBusy(true);
    setCancelError("");
    try {
      if (choice === "invoice") {
        return onInspection?.(ticket, await api.invoice(ticket.id, {
          request_id: request, price_id: agreed!.id, inspection_only: true, free_reason: null, warehouse_id: bill!.branch_id ?? branchId,
          customer_id: null, payments: [], stage: over!.stage.id,
        }));
      }
      const out = await api.cancel(ticket.id, {
        ...(cancelReason.trim() ? { internal_note: cancelReason.trim() } : {}),
        ...(choice ? { held: choice } : {}), ...(choice === "back" ? { request_id: request, warehouse_id: branchId } : {}), ...(old ? { before_from: outOf.sent } : {}),
      });
      onSaved(out.item);
      onClose();
    } catch (err) {
      // Taken since this window opened, or its money couldn't be read then.
      if (err instanceof RepairsError && (err.code === "money_held" || (choice === "invoice" && err.status === 409))) void read(ticket.id);
      setCancelError(shiftOr(said(err, choice === "invoice" ? "مقدرناش نعمل الفاتورة. جرّب تاني." : "تعذر إلغاء التذكرة")));
    } finally {
      setCancelBusy(false);
    }
  };

  return (
    <Dialog open={!!ticket} onOpenChange={(open) => !open && onClose()}>
      <DialogContent dir={lang === "en" ? "ltr" : "rtl"} initialFocus={() => question.current ?? title.current} className="max-h-[90vh] overflow-y-auto text-start sm:max-w-sm">
        <DialogHeader>
          <DialogTitle ref={title} tabIndex={-1} className="outline-none">{t("إلغاء تذكرة الصيانة؟")}</DialogTitle>
          <DialogDescription dir="ltr" className="text-start">
            {ticket ? `${ticket.tracking_code} · ${ticket.device_label}` : ""}
          </DialogDescription>
        </DialogHeader>
        {choice !== "invoice" && <p className="text-sm">{t("التذكرة هتفضل في القايمة كـ«ملغي»، ومش هتتشال. مفيش حذف.")}</p>}
        {ticket && <WipedNow ticket={ticket} fields={fields} />}
        {asks && (
          <fieldset ref={asking} tabIndex={-1} className="flex flex-col gap-2 outline-none">
            <legend className="mb-1 text-sm font-medium">{tf("العميل دافع {amount} قبل الفاتورة. نعمل فيها إيه؟", { amount: money(held) })}</legend>
            {choices.map((c) => (
              <label key={c.id} className="repairs-choice" data-selected={choice === c.id ? "true" : "false"}>
                <input type="radio" name="maint-cancel-money" value={c.id} checked={choice === c.id} onChange={() => { setChoice(c.id); setCancelError(""); }} />
                <span className="flex flex-col"><span>{c.name}</span>{c.hint && <span className="text-xs text-muted-foreground">{c.hint}</span>}</span>
              </label>
            ))}
            {old && <OutOfWhere amount={money(old)} branch={branchId} out={outOf} ask={pressed} onPick={() => setCancelError("")} />}
            {!choice && <p className="m-0 text-xs text-muted-foreground">{t("اختار عشان تقدر تكمّل.")}</p>}
          </fieldset>
        )}
        {choice !== "invoice" && (
          <label className="flex flex-col gap-1.5 text-sm" htmlFor="maint-cancel-reason">
            <span>{t("سبب الإلغاء (اختياري)")}</span>
            <Textarea
              id="maint-cancel-reason"
              rows={2}
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
            />
          </label>
        )}
        {cancelError && cancelError !== NO_SHIFT && (
          <p role="alert" className="text-destructive-ink text-sm">
            {cancelError}
          </p>
        )}
        {cancelError === NO_SHIFT && <NoShift refused />}
        <DialogFooter>
          <Button type="button" className={TOUCH} variant="outline" onClick={() => onClose()}>
            {t("رجوع")}
          </Button>
          <Button type="button" className={TOUCH} variant={choice === "invoice" ? "default" : "destructive"} disabled={cancelBusy || (asks && !choice)} onClick={() => void submitCancel()}>
            {t(choice === "invoice" ? (over ? "اعمل الفاتورة وسلّم الجهاز" : "كمّل للفاتورة") : cancelBusy ? "جارٍ الإلغاء..." : choice === "back" ? "رجّعها والغِ التذكرة" : "أيوه، الغِ التذكرة")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
