import { useCallback, useEffect, useState } from "react";
import { MessageCircle, Printer } from "lucide-react";
import { Button, buttonVariants } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/kit/dialog";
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
  const [messages, setMessages] = useState<TicketMessages | null>(null);
  const [failed, setFailed] = useState(false);
  const [kind, setKind] = useState<MessageId | null>(null);
  const [lang, setLang] = useState<"ar" | "en" | null>(null);

  const load = useCallback(async () => {
    setFailed(false);
    try {
      setMessages(await api.messages(ticket.id));
      setKind(null);
    } catch {
      setFailed(true);
    }
    // A stage or a note that changed changes the messages.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, ticket.id, ticket.updated_at]);
  useEffect(() => { void load(); }, [load]);

  const speaks = lang ?? messages?.lang;
  const chosen = messages?.items.find((m) => m.id === (kind ?? messages.suggested));
  const text = chosen && (speaks === "en" ? chosen.text_en : chosen.text);
  return (
    <div className="flex flex-col gap-3 text-sm">
      {messages && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-muted-foreground">{t("لغة الرسالة والإيصال")}</span>
            <span className="flex gap-1.5" role="group" aria-label={t("لغة الرسالة والإيصال")}>
              {([["ar", "عربي"], ["en", "English"]] as const).map(([id, name]) => (
                <button key={id} type="button" lang={id} className="repairs-chip" aria-pressed={speaks === id} onClick={() => setLang(id)}>{name}</button>
              ))}
            </span>
          </div>
          <div className="repairs-chips" role="group" aria-label={t("رسالة جاهزة")}>
            {messages.items.map((m) => (
              <button key={m.id} type="button" className="repairs-chip" aria-pressed={chosen?.id === m.id} onClick={() => setKind(m.id)}>{t(LABELS[m.id])}</button>
            ))}
          </div>
          <p className="repairs-message" lang={speaks} dir={speaks === "en" ? "ltr" : "rtl"} aria-label={t("الرسالة")}>{text}</p>
          <p className="m-0 text-xs text-muted-foreground">
            {messages.whatsapp
              ? t("تقدر تعدّلها في واتساب قبل ما تبعت.")
              : t("رقم العميل في التذكرة مش رقم واتساب كامل، فمش هينفع نفتح المحادثة.")}
          </p>
        </>
      )}
      {failed && (
        <p role="alert" className="m-0 text-destructive-ink">
          {t("مقدرناش نجهّز الرسايل.")}{" "}
          <button type="button" className="underline" onClick={() => void load()}>{t("جرّب تاني")}</button>
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {messages?.whatsapp && text && (
          <a className={buttonVariants()} href={`https://wa.me/${messages.whatsapp}?text=${encodeURIComponent(text)}`} target="_blank" rel="noopener noreferrer">
            <MessageCircle data-icon="inline-start" />
            {t("افتح واتساب")}
          </a>
        )}
        <Button type="button" variant="outline" onClick={() => void printDocument(`/repairs/tickets/${ticket.id}/receipt`, { lang: speaks })}>
          <Printer data-icon="inline-start" />
          {t("اطبع إيصال الاستلام")}
        </Button>
      </div>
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
