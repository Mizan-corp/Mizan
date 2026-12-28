import { useState } from "react";
import CustomerMessages, { type MessageLang, type ReadyMessages } from "@app/components/CustomerMessages";
import MessageConsent, { type Consent } from "@app/components/MessageConsent";
import { t } from "@app/platform/site/simple/simpleStrings";

/** The customer's ready WhatsApp message on an order's details, and what they answered to being messaged. */
export default function OrderMessages({ messages, onConsent, onOpened }: {
  messages: ReadyMessages;
  onConsent: (agreed: boolean) => Promise<Consent>;
  onOpened: (message: string, lang: MessageLang) => Promise<unknown>;
}) {
  const [lang, setLang] = useState<MessageLang>(messages.lang ?? "ar");
  // Who said no is told before the message, not after it.
  const refused = messages.consent?.agreed === false;
  const consent = <MessageConsent consent={messages.consent} save={onConsent} />;
  return (
    <div className="flex flex-col gap-3">
      <h3 className="m-0 text-xs font-semibold text-muted-foreground">{t("ابعت للعميل على واتساب")}</h3>
      {refused && consent}
      <CustomerMessages key={messages.suggested} messages={messages} lang={lang} onLang={setLang} onOpened={onOpened} langLabel={t("لغة الرسالة")}
        noNumber={t("رقم العميل في الطلب مش رقم واتساب كامل، فمش هينفع نفتح المحادثة.")} />
      {!refused && consent}
    </div>
  );
}
