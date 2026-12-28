import { useState, type ReactNode } from "react";
import { MessageCircle } from "lucide-react";
import { buttonVariants } from "@/components/kit/button";
import { t } from "@app/platform/site/simple/simpleStrings";
import "./customerMessages.css";

export type MessageLang = "ar" | "en";

/** Messages written for a customer in both languages; `suggested` is the one that fits now. */
export type ReadyMessages = {
  /** The customer's number for wa.me, or null when it can't be one. */
  whatsapp: string | null;
  suggested: string;
  items: { id: string; label: string; text: string; text_en: string }[];
};

/** Pick a ready message and its language, then open WhatsApp with it written. The person sends it:
 * nothing here sends by itself. `children` are more buttons beside «افتح واتساب». */
export default function CustomerMessages({ messages, lang, onLang, langLabel, noNumber, anyChat, children }: {
  messages: ReadyMessages;
  lang: MessageLang;
  onLang: (lang: MessageLang) => void;
  langLabel: string;
  /** What to say when the number can't open a chat. */
  noNumber: string;
  /** Without a number, still open WhatsApp with the message, to choose the chat there. */
  anyChat?: boolean;
  children?: ReactNode;
}) {
  const [picked, setPicked] = useState<string | null>(null);
  const chosen = messages.items.find((m) => m.id === picked) ?? messages.items.find((m) => m.id === messages.suggested);
  const text = chosen && (lang === "en" ? chosen.text_en : chosen.text);
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted-foreground">{langLabel}</span>
        <span className="flex gap-1.5" role="group" aria-label={langLabel}>
          {([["ar", "عربي"], ["en", "English"]] as const).map(([id, name]) => (
            <button key={id} type="button" lang={id} className="customer-chip" aria-pressed={lang === id} onClick={() => onLang(id)}>{name}</button>
          ))}
        </span>
      </div>
      <div className="flex flex-wrap gap-2" role="group" aria-label={t("رد جاهز")}>
        {messages.items.map((m) => (
          <button key={m.id} type="button" className="customer-chip" aria-pressed={chosen?.id === m.id} onClick={() => setPicked(m.id)}>{m.label}</button>
        ))}
      </div>
      <p className="customer-message" lang={lang} dir={lang === "en" ? "ltr" : "rtl"} aria-label={t("الرسالة")}>{text}</p>
      <p className="m-0 text-xs text-muted-foreground">
        {messages.whatsapp ? t("تقدر تعدّلها في واتساب قبل ما تبعت.") : noNumber}
      </p>
      <div className="flex flex-wrap gap-2">
        {(messages.whatsapp || anyChat) && text && (
          <a className={buttonVariants()} href={`https://wa.me/${messages.whatsapp ?? ""}?text=${encodeURIComponent(text)}`} target="_blank" rel="noopener noreferrer">
            <MessageCircle data-icon="inline-start" />
            {t("افتح واتساب")}
          </a>
        )}
        {children}
      </div>
    </>
  );
}
