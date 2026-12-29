import { useEffect, useState } from "react";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { t } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { callableNumber, type PhoneRule } from "@app/lib/phone";
import type { RepairsClient, Ticket } from "../api";
import { TOUCH } from "../ticketView";
import { NameInput, PhoneInput } from "./CustomerFields";

/** Put the customer's name or number right. Open while `ticket` is set. */
export default function CustomerDialog({ ticket, rule, api, onSaved, onClose }: {
  ticket: Ticket | null; rule: PhoneRule | null; api: RepairsClient; onSaved: (ticket: Ticket) => void; onClose: () => void;
}) {
  const dir = useUILang() === "en" ? "ltr" : "rtl";
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (ticket) { setName(ticket.customer_name); setPhone(ticket.customer_phone); setError(""); }
  }, [ticket]);
  const valid = name.trim() !== "" && (!rule || !!callableNumber(phone, rule));

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ticket || !valid || busy) return;
    setBusy(true);
    setError("");
    try {
      onSaved((await api.correctCustomer(ticket.id, { customer_name: name.trim(), customer_phone: phone.trim() })).item);
      onClose();
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : t("مقدرناش نحفظ. جرّب تاني."));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={!!ticket} onOpenChange={(open) => !open && onClose()}>
      <DialogContent dir={dir} className="text-start sm:max-w-md">
        <form onSubmit={save} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>{t("تصحيح بيانات العميل")}</DialogTitle>
            <DialogDescription className="text-start">{t("الرسايل وصفحة المتابعة هيمشوا على الرقم الجديد.")}</DialogDescription>
          </DialogHeader>
          <NameInput value={name} onChange={setName} />
          <PhoneInput value={phone} rule={rule} onChange={setPhone} />
          {error && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" className={TOUCH} onClick={onClose}>{t("إلغاء")}</Button>
            <Button type="submit" className={TOUCH} disabled={!valid || busy}>{t("حفظ")}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
