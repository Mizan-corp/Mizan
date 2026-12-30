// The warranty on a repair: its days, asked for when the device is handed over, and where the ticket stands since.
import { useEffect, useState } from "react";
import { Shield, ShieldCheck } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Input } from "@/components/kit/input";
import { date, daysFrom, readAmount, today } from "@/lib/format";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { RepairsClient, Ticket } from "../api";
import { said, TOUCH } from "../ticketView";

const LONGEST = 3650;

/** The days typed: null for none, undefined for what isn't a length. */
function daysOf(typed: string): number | null | undefined {
  if (!typed.trim()) return null;
  const n = readAmount(typed, 0)?.toNumber();
  return n && n >= 1 && n <= LONGEST ? n : undefined;
}

/** What is typed in the box, starting from `start`; read again when that or the ticket changes. */
function useDays(ticket: Ticket | null, start: number | null | undefined) {
  const [typed, setTyped] = useState("");
  const from = start ? String(start) : "";
  useEffect(() => setTyped(from), [ticket?.id, from]);
  return { typed, setTyped, days: daysOf(typed) };
}

/** For a window that hands the device over (`ends`: with its repair done). A shop that has no usual length isn't asked. */
export function useWarranty(ticket: Ticket | null, ends: boolean) {
  const { typed, setTyped, days } = useDays(ticket, ticket?.warranty_days);
  const asked = ends && !!ticket?.warranty_days;
  return { asked, typed, setTyped, wrong: asked && days === undefined, sent: asked && days !== undefined ? { warranty_days: days } : {} };
}

/** To the box when what is in it isn't a length: it says what is wrong itself. */
export const showDays = () => document.getElementById("repair-warranty")?.focus();

/** The box, and the last day it covers beside it as it is typed. `from`: the day the device was handed over; today when it is now. */
export function WarrantyField({ typed, onType, from = today() }: { typed: string; onType: (typed: string) => void; from?: string }) {
  const days = daysOf(typed);
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <label htmlFor="repair-warranty">{t("ضمان التصليح (بالأيام)")}</label>
      <div className="flex items-center gap-3">
        <Input id="repair-warranty" className="w-24 shrink-0 text-center pointer-coarse:h-11" dir="ltr" inputMode="numeric" autoComplete="off" maxLength={4}
          value={typed} onChange={(e) => onType(e.target.value)} aria-invalid={days === undefined} aria-describedby="repair-warranty-until" />
        <output id="repair-warranty-until" htmlFor="repair-warranty" className={days === undefined ? "text-destructive-ink" : days ? undefined : "text-muted-foreground"}>
          {days === undefined ? t("اكتب رقم من 1 لـ 3650.") : days ? tf("لحد {day}", { day: date(daysFrom(from, days)) }) : t("من غير ضمان")}
        </output>
      </div>
    </div>
  );
}

/** One line under the ticket's code, once the device is handed over repaired. `onChange`: for who may change it. */
export function WarrantyLine({ ticket, onChange }: { ticket: Ticket; onChange?: () => void }) {
  const cover = ticket.warranty;
  if (!cover || (!cover.until && !onChange)) return null;
  const Icon = cover.until && !cover.over ? ShieldCheck : Shield;
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      {cover.until ? (
        <span className="inline-flex items-center gap-1.5">
          <Icon aria-hidden="true" className={cover.over ? "size-4 text-muted-foreground" : "size-4 text-success-ink"} />
          <span>{t(cover.over ? "الضمان خلص يوم" : "في الضمان لحد")} <span className={cover.over ? undefined : "font-semibold"}>{date(cover.until)}</span></span>
        </span>
      ) : <span className="text-muted-foreground">{t("من غير ضمان")}</span>}
      {onChange && <Button type="button" className={TOUCH} variant="outline" onClick={onChange}>{t(cover.until ? "غيّر الضمان" : "اكتب ضمان")}</Button>}
    </div>
  );
}

/** Put it right after the handover, or give one after all. Open while `ticket` is set. */
export function WarrantyDialog({ ticket, handedOver, api, onSaved, onClose }: {
  ticket: Ticket | null; handedOver: string | null | undefined; api: RepairsClient; onSaved: (ticket: Ticket) => void; onClose: () => void;
}) {
  const dir = useUILang() === "en" ? "ltr" : "rtl";
  const { typed, setTyped, days } = useDays(ticket, ticket?.warranty?.days ?? ticket?.warranty_days);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => setError(""), [ticket]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ticket || busy) return;
    if (days === undefined) return showDays();
    setBusy(true);
    setError("");
    try {
      onSaved((await api.setWarranty(ticket.id, days)).item);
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
            <DialogTitle>{t("ضمان التصليح")}</DialogTitle>
            <DialogDescription className="text-start">{handedOver ? tf("بيتحسب من يوم التسليم، {day}.", { day: date(handedOver) }) : t("بيتحسب من يوم التسليم.")}</DialogDescription>
          </DialogHeader>
          <WarrantyField typed={typed} onType={setTyped} from={handedOver ?? undefined} />
          {error && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" className={TOUCH} onClick={onClose}>{t("إلغاء")}</Button>
            <Button type="submit" className={TOUCH} disabled={busy}>{t("حفظ")}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
