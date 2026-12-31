// A device that comes back after it was handed over: found while it is taken in, and named on both of its tickets.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/kit/button";
import { date } from "@/lib/format";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useTenantNav } from "@app/lib/tenant";
import type { EarlierRepair, RepairsClient, Ticket, TicketDetail } from "../api";
import { TOUCH, TOUCH_LINK } from "../ticketView";

/** Its warranty in a few words. */
function cover(of: Pick<EarlierRepair, "warranty">): string {
  const until = of.warranty?.until;
  return !until ? t("من غير ضمان") : `${t(of.warranty!.over ? "الضمان خلص يوم" : "في الضمان لحد")} ${date(until)}`;
}

/** What was repaired before for this phone or this serial, under the box it is typed in. Nothing found, nothing shown. */
export function EarlierRepairs({ phone, serial, api, onPick }: { phone?: string; serial?: string; api: RepairsClient; onPick: (id: string) => void }) {
  const [found, setFound] = useState<EarlierRepair[]>([]);
  const asked = phone ? `phone=${phone}` : serial ? `serial=${serial}` : "";
  useEffect(() => {
    setFound([]);
    if (!asked) return;
    let current = true;
    const timer = setTimeout(() => {
      api.earlier(phone ? { phone } : { serial: serial! }).then((rows) => { if (current) setFound(rows); }).catch(() => {}); // a help, not a step: booking goes on without it
    }, 300);
    return () => { current = false; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, asked]);
  if (!found.length) return null;
  return (
    <ul aria-label={t("اتصلّح عندك قبل كده")} className="m-0 flex list-none flex-col gap-2 rounded-lg bg-muted/60 p-3 text-sm">
      <li aria-hidden="true" className="text-xs text-muted-foreground">{t("اتصلّح عندك قبل كده")}</li>
      {found.map((r) => (
        <li key={r.id} className="flex flex-wrap items-center justify-between gap-2">
          <span className="min-w-0">
            <bdi>{r.device_label}</bdi>
            <span className="block text-xs text-muted-foreground">{tf("اتسلّم {day}", { day: date(r.handed_over_on) })} · {cover(r)}</span>
          </span>
          <Button type="button" variant="outline" className={TOUCH} aria-label={tf("الجهاز رجع: {device}", { device: r.device_label })} onClick={() => onPick(r.id)}>{t("الجهاز رجع")}</Button>
        </li>
      ))}
    </ul>
  );
}

/** At the top of the new ticket's form: which one it came back from. `onDrop`: it isn't that device after all. */
export function CameFrom({ before, onDrop }: { before: EarlierRepair; onDrop: () => void }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-muted/60 p-3 text-sm">
      <div className="flex flex-col gap-0.5">
        <span>{t("راجع من")} <bdi dir="ltr">{before.tracking_code}</bdi></span>
        <span className="font-semibold">{cover(before)}</span>
        <span className="text-xs text-muted-foreground">{tf("اتسلّم {day}", { day: date(before.handed_over_on) })}</span>
      </div>
      <Button type="button" variant="outline" className={TOUCH} onClick={onDrop}>{t("مش نفس الجهاز")}</Button>
    </div>
  );
}

/** On a ticket's page: the one its device came back from, and those it came back on since. */
export function ReturnLines({ ticket, since }: { ticket: Ticket; since: TicketDetail["came_back"] }) {
  const { tenantTo } = useTenantNav();
  const link = (id: string, code: string) => <Link className={`${TOUCH_LINK} text-primary underline`} to={tenantTo(`/repairs/tickets/${id}`)}><bdi dir="ltr">{code}</bdi></Link>;
  return (
    <>
      {ticket.returned && (
        <p className="m-0 text-sm">{t(ticket.returned.covered ? "رجع في الضمان من" : "راجع من")} {link(ticket.returned.id, ticket.returned.tracking_code)}</p>
      )}
      {since?.map((r) => <p key={r.id} className="m-0 text-sm">{tf("رجع يوم {day}:", { day: date(r.on) })} {link(r.id, r.tracking_code)}</p>)}
    </>
  );
}
