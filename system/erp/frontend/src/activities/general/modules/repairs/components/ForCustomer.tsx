import { useEffect, useState } from "react";
import { Printer } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import CustomerMessages, { type ReadyMessages } from "@app/components/CustomerMessages";
import MessageConsent from "@app/components/MessageConsent";
import { useAuth } from "@/stores/auth";
import { printDocument } from "@app/lib/documents";
import { t } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { Stage } from "@app/framework/stages";
import type { RepairsClient, Ticket } from "../api";
import { isClosed } from "../ticketView";

/** What a ticket gives its customer: a message ready for WhatsApp, the one that fits its stage first,
 * and the printed receipt (the intake's, then the handover's), both in the customer's language. The team sends the message. `quiet`: another
 * button is the next step; `onSent`: the message that fits was opened in WhatsApp. `changes`: how often the ticket was changed on
 * this screen. The message names amounts, so one written before the last change is never sent: it waits for the new one. */
export default function ForCustomer({ ticket, stages, api, changes, quiet, onSent }: {
  ticket: Ticket; stages: Stage[]; api: RepairsClient; changes?: number; quiet?: boolean; onSent?: () => void;
}) {
  const manage = useAuth((s) => s.can)("repairs:manage");
  const now = `${ticket.id}:${changes ?? ticket.updated_at}`;
  const [got, setGot] = useState<{ ticket: string; at: string; messages: ReadyMessages | null } | null>(null);
  const [tries, setTries] = useState(0);
  const [lang, setLang] = useState<"ar" | "en" | null>(null);
  useEffect(() => {
    let current = true; // an answer asked for before the last change says nothing of it
    void (async () => {
      let messages: ReadyMessages | null = null;
      try {
        messages = await api.messages(ticket.id);
      } catch { /* said below, with the way to ask again */ }
      if (current) setGot({ ticket: ticket.id, at: now, messages });
    })();
    return () => { current = false; };
  }, [api, ticket.id, now, tries]);
  const messages = got?.ticket === ticket.id ? got.messages : null;
  const waiting = got?.at !== now;

  const speaks = lang ?? (messages ? messages.lang ?? "ar" : undefined);
  const receipt = (
    <Button type="button" variant="outline" onClick={() => void printDocument(`/repairs/tickets/${ticket.id}/receipt`, { lang: speaks })}>
      <Printer data-icon="inline-start" />
      {t(!ticket.cancelled && isClosed(ticket, stages) ? "اطبع إيصال التسليم" : "اطبع إيصال الاستلام")}
    </Button>
  );
  // Who said no is told before the message, not after it.
  const refused = messages?.consent?.agreed === false;
  const consent = messages && !messages.sample && <MessageConsent consent={messages.consent} save={manage ? (agreed) => api.setConsent(ticket.id, agreed) : undefined} />;
  return (
    <div className="flex flex-col gap-3 text-sm">
      {got && !got.messages && !waiting && (
        <p role="alert" className="m-0 text-destructive-ink">
          {t("مقدرناش نجهّز الرسايل.")}{" "}
          <button type="button" className="underline" onClick={() => { setGot(null); setTries(tries + 1); }}>{t("جرّب تاني")}</button>
        </p>
      )}
      {refused && consent}
      {messages && speaks ? (
        // The message they chose stays theirs until another one fits.
        <CustomerMessages key={`${ticket.id}:${messages.suggested}`} waiting={waiting} lang={speaks} onLang={setLang} langLabel={t("لغة الرسالة والإيصال")}
          messages={messages} quiet={quiet} onOpened={async (message, inLang) => {
            await api.messageOpened(ticket.id, message, inLang);
            if (message === messages.suggested) onSent?.();
          }}
          noNumber={t("رقم العميل في التذكرة مش رقم واتساب كامل، فمش هينفع نفتح المحادثة.")}>
          {receipt}
        </CustomerMessages>
      ) : <div>{receipt}</div>}
      {!refused && consent}
    </div>
  );
}

/** The same, right after a ticket is booked or reaches a stage the customer is told about. */
export function ForCustomerDialog({ ticket, stages, title, api, onClose }: {
  ticket: Ticket | null; stages: Stage[]; title: string; api: RepairsClient; onClose: () => void;
}) {
  const dir = useUILang() === "en" ? "ltr" : "rtl";
  return (
    <Dialog open={!!ticket} onOpenChange={(open) => !open && onClose()}>
      <DialogContent dir={dir} className="max-h-[90vh] overflow-y-auto text-start sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription className="text-start">
            {ticket && <><bdi dir="ltr">{ticket.tracking_code}</bdi> · <bdi>{ticket.device_label}</bdi></>}
          </DialogDescription>
        </DialogHeader>
        {ticket && <ForCustomer ticket={ticket} stages={stages} api={api} />}
      </DialogContent>
    </Dialog>
  );
}
