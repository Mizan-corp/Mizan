import { useState } from "react";
import CustomerMessages, { type MessageLang, type ReadyMessages } from "@app/components/CustomerMessages";
import MessageConsent, { type Consent } from "@app/components/MessageConsent";
import { t } from "@app/platform/site/simple/simpleStrings";
import { REPLY_LABEL, defaultReply, replyText, type OrderItem, type ReplyId, type ShopName } from "@app/platform/site/simple/todayModel";
import type { SiteOrder } from "./siteOrders";

/** The order as the Studio's «اللي وصلك» writes its replies about it: the same words in both places. */
function asToday(o: SiteOrder): OrderItem {
  return {
    kind: "order", id: o.id, ref: o.order_number, at: o.created_at, new: false, status: o.status, next: null, waiting: false,
    name: o.customer_name, phone: o.customer_phone, wa: o.wa ?? null, lang: o.lang, amount: o.total_amount,
    payment: o.payment_method, paid: o.payment_status === "paid", address: o.delivery_address, note: o.notes, lines: [],
    delivery: o.delivery_type,
  };
}

/** The message that fits the order's stage first, then «وصلنا الطلب» and a general one. A message about
 * a stage it hasn't reached is never offered. */
export function orderMessages(order: SiteOrder, shop: ShopName): ReadyMessages {
  const item = asToday(order);
  const suggested = defaultReply(item);
  const kinds = [...new Set<ReplyId>([suggested, "received", "about"])];
  return {
    whatsapp: item.wa,
    suggested,
    items: kinds.map((id) => ({ id, label: t(REPLY_LABEL[id]), text: replyText(item, id, "ar", shop), text_en: replyText(item, id, "en", shop) })),
  };
}

/** The customer's ready WhatsApp message on an order's details, under what they answered to being messaged. */
export default function OrderMessages({ order, shop, onConsent }: {
  order: SiteOrder;
  shop: ShopName;
  onConsent: (agreed: boolean) => Promise<Consent>;
}) {
  const [lang, setLang] = useState<MessageLang>(order.lang ?? "ar");
  return (
    <div className="flex flex-col gap-3">
      <h3 className="m-0 text-xs font-semibold text-muted-foreground">{t("ابعت للعميل على واتساب")}</h3>
      <MessageConsent consent={order.consent ?? null} save={onConsent} />
      <CustomerMessages key={order.status} messages={orderMessages(order, shop)} lang={lang} onLang={setLang} langLabel={t("لغة الرسالة")}
        noNumber={t("رقم العميل في الطلب مش رقم واتساب كامل، فمش هينفع نفتح المحادثة.")} />
    </div>
  );
}
