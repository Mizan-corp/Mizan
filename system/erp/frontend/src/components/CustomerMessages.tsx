import { useId, useState, type ReactNode } from "react";
import { MessageCircle } from "lucide-react";
import { Button, buttonVariants } from "@/components/kit/button";
import { t } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import Choices from "./Choices";
import type { Consent } from "./MessageConsent";
import { messageText } from "./messageText";
import "./messageStrings";
import "./customerMessages.css";

export type MessageLang = "ar" | "en";

/** Messages the server wrote for a customer (platform/messaging), the ones true of the record now. */
export type ReadyMessages = {
  /** The customer's number for wa.me, or null when it can't be one. */
  whatsapp: string | null;
  /** A sample record: its message can be read, not sent. */
  sample?: boolean;
  /** The language the customer wrote in; null when they wrote no letters. */
  lang: MessageLang | null;
  /** The one that fits now. */
  suggested: string | null;
  items: { id: string; name: string; name_en: string; text: string; text_en: string }[];
  /** What they answered to being messaged; null when nobody asked. */
  consent: Consent | null;
};

/** What a screen tells the server when someone opens WhatsApp with a message (POST /customer-messages/opened). */
export type OpenedMessage = { record: string; record_id: string; message: string; lang: MessageLang };

/** The message that fits and the button that opens WhatsApp with it written. The person sends it: nothing here
 * sends by itself. «تغيير» opens its language and the other messages; `children` are more buttons beside it. */
export default function CustomerMessages({ messages, lang, onLang, onOpened, langLabel, noNumber, anyChat, hint = true, quiet, waiting, children }: {
  messages: Pick<ReadyMessages, "whatsapp" | "sample" | "suggested" | "items">;
  lang: MessageLang;
  onLang: (lang: MessageLang) => void;
  /** Someone opened WhatsApp with this message. The chat opens whether or not that is saved. Without it, nothing is kept. */
  onOpened?: (message: string, lang: MessageLang) => Promise<unknown>;
  langLabel: string;
  /** What to say when the number can't open a chat. */
  noNumber?: string;
  /** Without a number, still open WhatsApp with the message, to choose the chat there. */
  anyChat?: boolean;
  /** Say that the text can be changed in WhatsApp; a list says it once for all its messages. */
  hint?: boolean;
  /** Opening WhatsApp isn't the screen's main step. */
  quiet?: boolean;
  /** These words are from before the record's last change and the new ones are on their way: they aren't sent. */
  waiting?: boolean;
  children?: ReactNode;
}) {
  const english = useUILang() === "en";
  const options = useId();
  const [changing, setChanging] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const chosen = messages.items.find((m) => m.id === picked) ?? messages.items.find((m) => m.id === messages.suggested);
  const text = chosen && (lang === "en" ? chosen.text_en : chosen.text);
  return (
    <>
      <p className="customer-message" aria-busy={waiting} lang={lang} dir={lang === "en" ? "ltr" : "rtl"} aria-label={t("الرسالة")}>{text && messageText(text)}</p>
      {(!messages.whatsapp || hint) && (
        <p className="m-0 text-xs text-muted-foreground">{waiting ? t("حصل تغيير، بنكتب الرسالة من جديد...") : messages.sample ? t("دي بيانات تجريبية، فمفيش رسالة بتتبعت منها.") : messages.whatsapp ? t("تقدر تعدّلها في واتساب قبل ما تبعت.") : noNumber}</p>
      )}
      <div className="flex flex-wrap gap-2">
        {(messages.whatsapp || (anyChat && !messages.sample)) && chosen && text && (waiting ? (
          <Button type="button" variant={quiet ? "outline" : "default"} disabled><MessageCircle data-icon="inline-start" />{t("افتح واتساب")}</Button>
        ) : (
          <a className={buttonVariants({ variant: quiet ? "outline" : "default" })} href={`https://wa.me/${messages.whatsapp ?? ""}?text=${encodeURIComponent(text)}`} target="_blank" rel="noopener noreferrer"
            onClick={() => void onOpened?.(chosen.id, lang).catch(() => {})}>
            <MessageCircle data-icon="inline-start" />
            {t("افتح واتساب")}
          </a>
        ))}
        <Button type="button" variant="outline" aria-expanded={changing} aria-controls={options} onClick={() => setChanging(!changing)}>
          {t("تغيير")}
        </Button>
        {children}
      </div>
      <div id={options} hidden={!changing} className="flex flex-col gap-3">
        <Row label={langLabel}>
          <Choices label={langLabel} picked={lang} onPick={(id) => id && onLang(id)} options={[{ id: "ar", name: "عربي", lang: "ar" }, { id: "en", name: "English", lang: "en" }]} />
        </Row>
        {messages.items.length > 1 && (
          <Row label={t("رد جاهز")}>
            <Choices label={t("رد جاهز")} picked={chosen?.id ?? null} onPick={(id) => id && setPicked(id)}
              options={messages.items.map((m) => ({ id: m.id, name: english ? m.name_en : m.name }))} />
          </Row>
        )}
      </div>
    </>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-xs text-muted-foreground" aria-hidden>{label}</span>
      {children}
    </div>
  );
}
