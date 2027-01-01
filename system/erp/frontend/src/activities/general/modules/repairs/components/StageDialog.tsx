import { Fragment, useEffect, useState } from "react";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Textarea } from "@/components/kit/textarea";
import type { Stage } from "@app/framework/stages";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { RepairsError, type RepairsClient, type Ticket } from "../api";
import { currentKey, endsRepair, ladderOf, ticketStageName, TOUCH } from "../ticketView";
import type { FieldDef } from "@app/lib/workspace";
import { WipedNow } from "./Private";
import TicketHistory from "./TicketHistory";
import { showDays, useWarranty, WarrantyField } from "./Warranty";

/** Pressed near the window's edge, a stage's reason opens past it: brought into view. */
const inView = (line: HTMLElement | null) => line?.scrollIntoView?.({ block: "nearest" });

/** Move a ticket to another stage and/or change its two notes, with its history below. Open while
 * `ticket` is set. It isn't handed over with money held for it and no invoice. Handing it over with no invoice is asked about first, and
 * takes a reason; `onInvoice` is there for who may make one, of the price its customer agreed to. */
export default function StageDialog({ ticket, stages, fields = [], api, onSaved, onClose, onInvoice }: {
  ticket: Ticket | null; stages: Stage[]; fields?: FieldDef[]; api: RepairsClient; onSaved: (ticket: Ticket) => void; onClose: () => void; onInvoice?: (ticket: Ticket) => void;
}) {
  const lang = useUILang();
  const dir = lang === "en" ? "ltr" : "rtl";
  const [stepValue, setStepValue] = useState("");
  const [refused, setRefused] = useState({ id: "", press: 0 });
  const [publicNote, setPublicNote] = useState("");
  const [internalNote, setInternalNote] = useState("");
  const [stepBusy, setStepBusy] = useState(false);
  const [stepError, setStepError] = useState("");
  const [unbilled, setUnbilled] = useState("");
  const [priced, setPriced] = useState(true);
  const [held, setHeld] = useState(false);
  const [reason, setReason] = useState("");
  const [pressed, setPressed] = useState(false);
  const missing = unbilled !== "" && reason.trim().length < 3;
  const warranty = useWarranty(ticket, !!ticket && stepValue !== currentKey(ticket) && endsRepair(ticket, stages, stepValue));
  useEffect(() => {
    if (!ticket) return;
    setStepValue(currentKey(ticket));
    setRefused({ id: "", press: 0 });
    setPublicNote(ticket.public_note ?? "");
    setInternalNote(ticket.internal_note ?? "");
    setStepError("");
    setHeld(false);
    setUnbilled("");
    setReason("");
    setPressed(false);
  }, [ticket]);

  const submitStep = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ticket || stepBusy) return;
    if (missing) return setPressed(true);
    if (warranty.wrong) return showDays();
    setStepBusy(true);
    setStepError("");
    setHeld(false);
    try {
      const out = await api.setStage(ticket.id, {
        stage: stepValue,
        public_note: publicNote.trim() || null,
        internal_note: internalNote.trim() || null,
        ...(unbilled ? { unbilled_reason: reason.trim() } : {}),
        ...warranty.sent,
      });
      onSaved(out.item);
      onClose();
    } catch (err) {
      if (err instanceof RepairsError && (err.code === "not_billed" || err.code === "not_priced")) {
        setUnbilled(err.message);
        setPriced(err.code === "not_billed");
        // Back under its warranty, that is the reason; it is still theirs to change.
        if (ticket.returned?.covered) setReason((typed) => typed || tf("ضمان {code}", { code: ticket.returned!.tracking_code }));
      } else {
        setHeld(err instanceof RepairsError && err.code === "money_held");
        setStepError(err instanceof Error && err.message ? err.message : t("تعذر حفظ المرحلة"));
      }
    } finally {
      setStepBusy(false);
    }
  };

  const name = (id: string) => ticketStageName(stages, id, lang);
  const ladder = ladderOf(stages, ticket ? currentKey(ticket) : undefined);
  const at = ticket ? ladder.findIndex((s) => s.id === currentKey(ticket)) : -1;
  const movable = (id: string) =>
    !!ticket && (id === currentKey(ticket) || !ticket.moves || ticket.moves.some((m) => m.id === id && m.how !== "cancel"));
  const goesBack = !!ticket?.moves?.some((m) => m.id === stepValue && m.how === "back");
  // Why a stage out of reach is: where the ticket may go from here.
  const back = ticket?.moves?.find((m) => m.how === "back");
  const onlyTo = !back ? t("المرحلة دي مش متاحة من هنا.")
    : tf(ticket?.moves?.some((m) => m.how === "forward") ? "من هنا تقدر ترجع لمرحلة «{stage}» بس، أو تكمّل لقدام." : "من هنا تقدر ترجع لمرحلة «{stage}» بس.",
      { stage: name(back.id) });
  return (
    <Dialog open={!!ticket} onOpenChange={(open) => !open && onClose()}>
      <DialogContent dir={dir} className="max-h-[90vh] overflow-y-auto text-start sm:max-w-md">
        <form onSubmit={submitStep} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>{t("تغيير مرحلة التذكرة")}</DialogTitle>
            <DialogDescription dir="ltr" className="text-start">
              {ticket ? `${ticket.tracking_code} · ${ticket.device_label}` : ""}
            </DialogDescription>
          </DialogHeader>
          {unbilled && (
            <>
              <p role="alert" className="m-0 text-sm leading-relaxed">{unbilled}</p>
              <div className="flex flex-col gap-1.5 text-sm">
                <label htmlFor="maint-unbilled">{t("ليه من غير فاتورة؟")}</label>
                <Textarea id="maint-unbilled" rows={2} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)}
                  placeholder={t("مثال: كشف من غير تصليح")} aria-invalid={pressed && missing} aria-describedby="maint-unbilled-hint" />
                <span id="maint-unbilled-hint" className={pressed && missing ? "text-xs text-destructive-ink" : "text-xs text-muted-foreground"}>
                  {t(pressed && missing ? "اكتب السبب عشان تكمّل من غير فاتورة." : "السبب واسمك هيفضلوا على التذكرة، وصاحب المحل يقدر يشوفهم.")}
                </span>
              </div>
            </>
          )}
          <div className={unbilled ? "hidden" : "flex flex-col gap-4"}>
            <div className="flex flex-col gap-2">
              <div className="repairs-current text-sm">
                <span className="text-muted-foreground">{t("المرحلة الحالية:")} </span>
                <span className="font-medium">{ticket ? name(currentKey(ticket)) : ""}</span>
              </div>
              <div
                className="repairs-ladder"
                role="progressbar"
                aria-label={t("المرحلة الحالية")}
                aria-valuemin={1}
                aria-valuemax={ladder.length}
                aria-valuenow={at + 1}
              >
                {ladder.map((s, index) => (
                  <span
                    key={s.id}
                    className="repairs-seg"
                    data-done={index <= at ? "true" : "false"}
                  />
                ))}
              </div>
            </div>
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-1 text-sm font-medium">{t("المرحلة الجديدة")}</legend>
              {ladder.map((s) => (
                <Fragment key={s.id}>
                  <label className="repairs-choice" data-selected={stepValue === s.id ? "true" : "false"} data-off={movable(s.id) ? undefined : "true"}
                    onClick={movable(s.id) ? undefined : () => setRefused((was) => ({ id: s.id, press: was.press + 1 }))}>
                    <input
                      type="radio"
                      name="maint-step"
                      value={s.id}
                      checked={stepValue === s.id}
                      disabled={!movable(s.id)}
                      onChange={() => { setStepValue(s.id); setRefused({ id: "", press: 0 }); }}
                    />
                    <span>{name(s.id)}</span>
                  </label>
                  {refused.id === s.id && <p key={refused.press} ref={inView} role="alert" className="m-0 scroll-mb-3 text-sm text-warning-ink">{onlyTo}</p>}
                </Fragment>
              ))}
            </fieldset>
            {warranty.asked && <WarrantyField typed={warranty.typed} onType={warranty.setTyped} />}
            {ticket && stepValue !== currentKey(ticket) && stages.find((s) => s.id === stepValue)?.kind === "done" && <WipedNow ticket={ticket} fields={fields} />}
            {goesBack && (
              <p className="text-sm text-warning-ink">
                {t("الرجوع مرحلة لازم معاه ملاحظة جديدة: اكتب السبب في ملاحظة للعميل أو ملاحظة داخلية.")}
              </p>
            )}
            <label className="flex flex-col gap-1.5 text-sm" htmlFor="maint-public-note">
              <span>{t("ملاحظة للعميل (اختياري)")}</span>
              <Textarea
                id="maint-public-note"
                rows={2}
                value={publicNote}
                onChange={(e) => setPublicNote(e.target.value)}
                placeholder={t("مثال: القطعة هتوصل يوم الأحد")}
              />
            </label>
            <label className="flex flex-col gap-1.5 text-sm" htmlFor="maint-internal-note">
              <span>{t("ملاحظة داخلية (لا تظهر للعميل)")}</span>
              <Textarea
                id="maint-internal-note"
                rows={2}
                value={internalNote}
                onChange={(e) => setInternalNote(e.target.value)}
              />
            </label>
            {ticket && <TicketHistory ticket={ticket} stages={stages} api={api} />}
          </div>
          {stepError && <p role="alert" className="m-0 text-sm text-destructive-ink">{stepError}</p>}
          {held && ticket && onInvoice && <Button type="button" className={`${TOUCH} self-start`} onClick={() => onInvoice(ticket)}>{t("اعمل الفاتورة")}</Button>}
          {unbilled ? (
            <DialogFooter>
              <Button type="button" className={TOUCH} variant="outline" onClick={() => { setUnbilled(""); setStepError(""); }}>{t("رجوع")}</Button>
              <Button type="submit" className={TOUCH} variant="outline" disabled={stepBusy}>{t(stepBusy ? "جارٍ الحفظ..." : "كمّل من غير فاتورة")}</Button>
              {ticket && priced && onInvoice && <Button type="button" className={TOUCH} onClick={() => onInvoice(ticket)}>{t("اعمل الفاتورة")}</Button>}
            </DialogFooter>
          ) : (
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => onClose()}>
                {t("إلغاء")}
              </Button>
              <Button type="submit" disabled={stepBusy}>
                {t(stepBusy ? "جارٍ الحفظ..." : "حفظ المرحلة")}
              </Button>
            </DialogFooter>
          )}
        </form>
      </DialogContent>
    </Dialog>
  );
}
