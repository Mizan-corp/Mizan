import { useEffect, useState } from "react";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Select } from "@/components/ui";
import { useBranch } from "@app/components/AppShell";
import { t } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { Branch, RepairsClient, Ticket } from "../api";
import { said, TOUCH } from "../ticketView";

/** Which branch takes the device in: the one this device works in, or another the person works in. In a shop of several. */
export function BookingBranch({ value, onChange }: { value: string; onChange: (branch: string) => void }) {
  const { warehouses, branchId } = useBranch();
  useEffect(() => { if (!value && branchId) onChange(branchId); }, [value, branchId, onChange]);
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <label htmlFor="maint-branch">{t("الفرع اللي استلم الجهاز")}</label>
      <Select id="maint-branch" className="pointer-coarse:h-11" value={value} onChange={(e) => onChange(e.target.value)}>
        {!value && <option value="">{t("اختار الفرع")}</option>}
        {warehouses.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
      </Select>
    </div>
  );
}

/** Send the device to another branch, or say where one with no branch is. Open while `ticket` is set. */
export function BranchDialog({ ticket, branches, sees, api, onSaved, onClose }: {
  ticket: Ticket | null; branches: Branch[]; /** The branches whose tickets this person sees, when not all. */ sees?: string[] | null; api: RepairsClient; onSaved: (ticket: Ticket) => void; onClose: () => void;
}) {
  const dir = useUILang() === "en" ? "ltr" : "rtl";
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { if (ticket) { setTo(""); setError(""); } }, [ticket]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ticket || !to || busy) return;
    setBusy(true);
    setError("");
    try {
      onSaved((await api.moveBranch(ticket.id, to)).item);
      onClose();
    } catch (err) {
      setError(said(err, "مقدرناش نحفظ. جرّب تاني."));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={!!ticket} onOpenChange={(open) => !open && onClose()}>
      <DialogContent dir={dir} className="text-start sm:max-w-md">
        <form onSubmit={save} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>{t(ticket?.branch ? "نقل الجهاز لفرع تاني" : "الجهاز في أنهي فرع؟")}</DialogTitle>
            <DialogDescription className="text-start">{t("التذكرة هتبان في الفرع ده. القطع والفاتورة بيفضلوا على فرعهم.")}</DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-1.5 text-sm">
            <label htmlFor="repair-branch">{t("الفرع")}</label>
            <Select id="repair-branch" className="pointer-coarse:h-11" value={to} onChange={(e) => setTo(e.target.value)}>
              <option value="">{t("اختار الفرع")}</option>
              {branches.filter((b) => b.id !== ticket?.branch?.id).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </Select>
            {to && sees && !sees.includes(to) && <p role="status" className="m-0 text-warning-ink">{t("بعد النقل التذكرة مش هتفتح عندك: كل فرع بيشوف تذاكره بس.")}</p>}
          </div>
          {error && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" className={TOUCH} onClick={onClose}>{t("إلغاء")}</Button>
            <Button type="submit" className={TOUCH} disabled={!to || busy}>{t(ticket?.branch ? "انقل الجهاز" : "حدد الفرع")}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
