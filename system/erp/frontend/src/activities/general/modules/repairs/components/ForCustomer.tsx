import { useCallback, useEffect, useState } from "react";
import { Printer } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import CustomerMessages from "@app/components/CustomerMessages";
import MessageConsent from "@app/components/MessageConsent";
import { useAuth } from "@/stores/auth";
import { printDocument } from "@app/lib/documents";
import { t } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { MessageId, RepairsClient, Ticket, TicketMessages } from "../api";

const LABELS: Record<MessageId, string> = {
  price: "موافقته على السعر",
  received: "استلمنا الجهاز",
  update: "وصل لفين",
  ready: "الجهاز جاهز",
  delivered: "شكراً بعد التسليم",
  general: "رسالة عامة",
};

/** What a ticket gives its customer: a message ready for WhatsApp, the one that fits its stage first,
 * and the printed intake receipt, both in the customer's language. The team sends the message. */
export default function ForCustomer({ ticket, api }: { ticket: Ticket; api: RepairsClient }) {
  const manage = useAuth((s) => s.can)("repairs:manage");
  const [messages, setMessages] = useState<TicketMessages | null>(null);
  const [failed, setFailed] = useState(false);
  const [lang, setLang] = useState<"ar" | "en" | null>(null);

  const load = useCallback(async () => {
    setFailed(false);
    try {
      setMessages(await api.messages(ticket.id));
    } catch {
      setFailed(true);
    }
    // A stage or a note that changed changes the messages.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, ticket.id, ticket.updated_at]);
  useEffect(() => { void load(); }, [load]);

  const speaks = lang ?? messages?.lang;
  const receipt = (
    <Button type="button" variant="outline" onClick={() => void printDocument(`/repairs/tickets/${ticket.id}/receipt`, { lang: speaks })}>
      <Printer data-icon="inline-start" />
      {t("اطبع إيصال الاستلام")}
    </Button>
  );
  return (
    <div className="flex flex-col gap-3 text-sm">
      {failed && (
        <p role="alert" className="m-0 text-destructive-ink">
          {t("مقدرناش نجهّز الرسايل.")}{" "}
          <button type="button" className="underline" onClick={() => void load()}>{t("جرّب تاني")}</button>
        </p>
      )}
      {messages && <MessageConsent consent={messages.consent} save={manage ? (agreed) => api.setConsent(ticket.id, agreed) : undefined} />}
      {messages && speaks ? (
        <CustomerMessages key={`${ticket.id}:${ticket.updated_at}`} lang={speaks} onLang={setLang} langLabel={t("لغة الرسالة والإيصال")}
          messages={{ ...messages, items: messages.items.map((m) => ({ ...m, label: t(LABELS[m.id]) })) }}
          noNumber={t("رقم العميل في التذكرة مش رقم واتساب كامل، فمش هينفع نفتح المحادثة.")}>
          {receipt}
        </CustomerMessages>
      ) : <div>{receipt}</div>}
    </div>
  );
}

/** The same, right after a ticket is booked or reaches a stage the customer is told about. */
export function ForCustomerDialog({ ticket, title, api, onClose }: {
  ticket: Ticket | null; title: string; api: RepairsClient; onClose: () => void;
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
        {ticket && <ForCustomer ticket={ticket} api={api} />}
      </DialogContent>
    </Dialog>
  );
}
