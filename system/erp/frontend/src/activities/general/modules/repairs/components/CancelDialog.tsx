import { useEffect, useState } from "react";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Textarea } from "@/components/kit/textarea";
import { t } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { RepairsClient, Ticket } from "../api";

/** Cancel a ticket, with an optional reason for the team. It stays in the list. Open while `ticket` is set. */
export default function CancelDialog({ ticket, api, onSaved, onClose }: {
  ticket: Ticket | null; api: RepairsClient; onSaved: (ticket: Ticket) => void; onClose: () => void;
}) {
  const dir = useUILang() === "en" ? "ltr" : "rtl";
  const [cancelReason, setCancelReason] = useState("");
  const [cancelBusy, setCancelBusy] = useState(false);
  const [cancelError, setCancelError] = useState("");
  useEffect(() => {
    if (!ticket) return;
    setCancelReason("");
    setCancelError("");
  }, [ticket]);

  const submitCancel = async () => {
    if (!ticket || cancelBusy) return;
    setCancelBusy(true);
    setCancelError("");
    try {
      const out = await api.cancel(ticket.id, cancelReason.trim() || null);
      onSaved(out.item);
      onClose();
    } catch (err) {
      setCancelError(err instanceof Error && err.message ? err.message : t("تعذر إلغاء التذكرة"));
    } finally {
      setCancelBusy(false);
    }
  };

  return (
    <Dialog open={!!ticket} onOpenChange={(open) => !open && onClose()}>
      <DialogContent dir={dir} className="text-start sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>{t("إلغاء تذكرة الصيانة؟")}</DialogTitle>
          <DialogDescription dir="ltr" className="text-start">
            {ticket ? `${ticket.tracking_code} · ${ticket.device_label}` : ""}
          </DialogDescription>
        </DialogHeader>
        <p className="text-sm">{t("التذكرة هتفضل في القايمة كـ«ملغي»، ومش هتتشال. مفيش حذف.")}</p>
        <label className="flex flex-col gap-1.5 text-sm" htmlFor="maint-cancel-reason">
          <span>{t("سبب الإلغاء (اختياري)")}</span>
          <Textarea
            id="maint-cancel-reason"
            rows={2}
            value={cancelReason}
            onChange={(e) => setCancelReason(e.target.value)}
          />
        </label>
        {cancelError && (
          <p role="alert" className="text-destructive-ink text-sm">
            {cancelError}
          </p>
        )}
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => onClose()}>
            {t("رجوع")}
          </Button>
          <Button type="button" variant="destructive" disabled={cancelBusy} onClick={() => void submitCancel()}>
            {t(cancelBusy ? "جارٍ الإلغاء..." : "أيوه، الغِ التذكرة")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
