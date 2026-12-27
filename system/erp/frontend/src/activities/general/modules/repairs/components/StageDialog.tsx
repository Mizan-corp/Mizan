import { useEffect, useState } from "react";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Textarea } from "@/components/kit/textarea";
import type { Stage } from "@app/framework/stages";
import { t } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { RepairsClient, Ticket } from "../api";
import { currentKey, ticketStageName } from "../ticketView";
import TicketHistory from "./TicketHistory";

/** Move a ticket to another stage and/or change its two notes, with its history below. Open while
 * `ticket` is set. */
export default function StageDialog({ ticket, stages, api, onSaved, onClose }: {
  ticket: Ticket | null; stages: Stage[]; api: RepairsClient; onSaved: (ticket: Ticket) => void; onClose: () => void;
}) {
  const lang = useUILang();
  const dir = lang === "en" ? "ltr" : "rtl";
  const [stepValue, setStepValue] = useState("");
  const [publicNote, setPublicNote] = useState("");
  const [internalNote, setInternalNote] = useState("");
  const [stepBusy, setStepBusy] = useState(false);
  const [stepError, setStepError] = useState("");
  useEffect(() => {
    if (!ticket) return;
    setStepValue(currentKey(ticket));
    setPublicNote(ticket.public_note ?? "");
    setInternalNote(ticket.internal_note ?? "");
    setStepError("");
  }, [ticket]);

  const submitStep = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ticket || stepBusy) return;
    setStepBusy(true);
    setStepError("");
    try {
      const out = await api.setStage(ticket.id, {
        stage: stepValue,
        public_note: publicNote.trim() || null,
        internal_note: internalNote.trim() || null,
      });
      onSaved(out.item);
      onClose();
    } catch (err) {
      setStepError(err instanceof Error && err.message ? err.message : t("تعذر حفظ المرحلة"));
    } finally {
      setStepBusy(false);
    }
  };

  const name = (id: string) => ticketStageName(stages, id, lang);
  // The ladder: the visible stages a ticket moves through (a cancel is its own action).
  const ladder = stages.filter((s) => !s.hidden && s.kind !== "cancelled");
  const at = ticket ? ladder.findIndex((s) => s.id === currentKey(ticket)) : -1;
  const movable = (id: string) =>
    !!ticket && (id === currentKey(ticket) || !ticket.moves || ticket.moves.some((m) => m.id === id && m.how !== "cancel"));
  const goesBack = !!ticket?.moves?.some((m) => m.id === stepValue && m.how === "back");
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
          <div className="flex flex-col gap-4">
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
                <label key={s.id} className="repairs-choice" data-selected={stepValue === s.id ? "true" : "false"}>
                  <input
                    type="radio"
                    name="maint-step"
                    value={s.id}
                    checked={stepValue === s.id}
                    disabled={!movable(s.id)}
                    onChange={() => setStepValue(s.id)}
                  />
                  <span>{name(s.id)}</span>
                </label>
              ))}
            </fieldset>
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
            {stepError && (
              <p role="alert" className="text-destructive-ink text-sm">
                {stepError}
              </p>
            )}
            {ticket && <TicketHistory ticket={ticket} stages={stages} api={api} />}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onClose()}>
              {t("إلغاء")}
            </Button>
            <Button type="submit" disabled={stepBusy}>
              {t(stepBusy ? "جارٍ الحفظ..." : "حفظ المرحلة")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
