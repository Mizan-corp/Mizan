import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ListState, PageHeader } from "@/components/app/shared";
import { Button } from "@/components/kit/button";
import { api, ApiError } from "@/lib/api";
import CustomerMessages, { type MessageLang, type OpenedMessage } from "@app/components/CustomerMessages";
import { writeWhen } from "@app/framework/stages";
import { TenantLink } from "@app/lib/tenant";
import { UNSENT, WAITING } from "@app/lib/waiting";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import "./customerMessagesStrings";

/** A message ready to send (GET /customer-messages/waiting), written from its record as it is now. */
export type WaitingMessage = {
  id: string; record: string; record_id: string; message: string; name: string; name_en: string; text: string; text_en: string;
  whatsapp: string; lang: MessageLang | null; customer: string; ref: string; link: string; since: string;
};

function Waiting({ item, onOpened, onDrop }: {
  item: WaitingMessage;
  onOpened: (lang: MessageLang) => Promise<unknown>;
  onDrop: () => Promise<unknown>;
}) {
  const ui = useUILang();
  const [lang, setLang] = useState<MessageLang>(item.lang ?? "ar");
  const [state, setState] = useState<"idle" | "busy" | "failed">("idle");
  const drop = () => {
    setState("busy");
    onDrop().catch(() => setState("failed"));
  };
  return (
    <li className="flex flex-col gap-3 rounded-xl border bg-card p-4">
      <div className="flex flex-col gap-1">
        <h2 className="m-0 text-base font-semibold"><bdi>{item.customer}</bdi></h2>
        <p className="m-0 flex flex-wrap gap-x-2 text-sm text-muted-foreground">
          <span>{ui === "en" ? item.name_en : item.name}</span>
          <TenantLink to={item.link} className="whitespace-nowrap underline underline-offset-4"><bdi dir="ltr">{item.ref}</bdi></TenantLink>
          <span>{tf("مستنية من {when}", { when: writeWhen(item.since, ui === "en" ? "en" : "ar", "short") })}</span>
        </p>
      </div>
      <CustomerMessages lang={lang} onLang={setLang} langLabel={t("لغة الرسالة")} hint={false} onOpened={(_, inLang) => onOpened(inLang)}
        messages={{ whatsapp: item.whatsapp, suggested: item.message,
          items: [{ id: item.message, name: item.name, name_en: item.name_en, text: item.text, text_en: item.text_en }] }}>
        <Button type="button" variant="ghost" className="pointer-coarse:h-11" disabled={state === "busy"} onClick={drop}>{t("مش هبعتها")}</Button>
      </CustomerMessages>
      {state === "failed" && <p role="alert" className="m-0 text-sm text-destructive-ink">{t("مقدرناش نشيل الرسالة. جرّب تاني.")}</p>}
    </li>
  );
}

/** Every message waiting for someone of the team to send it, about the records they may open. */
export default function CustomerMessagesPage() {
  const ui = useUILang();
  const client = useQueryClient();
  const [last, setLast] = useState<{ item: WaitingMessage; sent: boolean } | null>(null);
  const list = useQuery({ queryKey: [...UNSENT, "list"], queryFn: () => api.get<{ items: WaitingMessage[] }>("/customer-messages/waiting") });

  const done = async (item: WaitingMessage, sent: boolean, call: Promise<unknown>) => {
    await call;
    setLast({ item, sent });
    await client.invalidateQueries({ queryKey: WAITING });
  };
  const items = list.data?.items ?? [];
  const denied = list.error instanceof ApiError && list.error.status === 403;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("رسايل للعملاء")} description={denied ? undefined : t("افتح الرسالة في واتساب، عدّلها لو حبيت، وابعتها من موبايل المحل.")} />
      <p role="status" className={last ? "m-0 rounded-lg bg-muted p-3 text-sm" : "sr-only"}>
        {last && (
          <>
            {tf(last.sent ? "علّمنا رسالة «{name}» لـ {customer} إنها اتبعتت. لو ما بعتّهاش، هتلاقيها في"
              : "شيلنا رسالة «{name}» لـ {customer}. لو غيّرت رأيك، هتلاقيها في",
            { name: ui === "en" ? last.item.name_en : last.item.name, customer: `\u2068${last.item.customer}\u2069` })}{" "}
            <TenantLink to={last.item.link} className="whitespace-nowrap underline underline-offset-4"><bdi dir="ltr">{last.item.ref}</bdi></TenantLink>.
          </>
        )}
      </p>
      <ListState status={list.data || denied ? "ready" : list.isError ? "error" : "loading"} isEmpty={items.length === 0} onRetry={() => void list.refetch()}
        emptyTitle={t(denied ? "حسابك مش بيبعت رسايل للعملاء" : "مفيش رسايل مستنية")}
        emptyDescription={t(denied ? "اطلب من صاحب المحل." : "لما يبقى فيه حاجة تتقال لعميل، رسالتها هتظهر هنا.")}>
        <ul className="m-0 grid list-none gap-4 p-0 lg:grid-cols-2">
          {items.map((item) => (
            <Waiting key={item.id} item={item} onDrop={() => done(item, false, api.post(`/customer-messages/waiting/${item.id}/drop`, {}))}
              onOpened={(lang) => done(item, true, api.post("/customer-messages/opened",
                { record: item.record, record_id: item.record_id, message: item.message, lang } satisfies OpenedMessage))} />
          ))}
        </ul>
      </ListState>
    </div>
  );
}
