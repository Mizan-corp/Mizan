/**
 * Website tab form-submissions inbox: messages visitors send through published
 * contact-form blocks. Read surface over /site/forms; the only action is
 * marking a message read. Unread messages show a badge until marked.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { ListState } from "@/components/app/shared";
import { Badge } from "@/components/kit/badge";
import { Button } from "@/components/kit/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/kit/table";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { WAITING } from "@app/lib/waiting";
import { LIVE, listStatus } from "./api";
import { createSiteFormsClient, type SiteFormAnswer, type SiteFormSubmission, type SiteFormSubmissionsList } from "./siteForms";
import { orderDate } from "./WebsiteOrders";
import { inLang } from "./websiteStrings";

/**
 * The wa.me address for the phone a visitor left, the way the kit writes the owner's own number
 * (simple/kit.py whatsapp_digits): Arabic-Indic digits read as digits, a leading 00 or + dropped,
 * an Egyptian mobile written locally (01xxxxxxxxx) given its country code. Null when the text
 * does not hold a usable number, so no link is shown for it.
 */
export function whatsappHref(phone: string | undefined): string | null {
  if (!phone) return null;
  let digits = phone
    .replace(/[\u0660-\u0669]/g, (d) => String(d.charCodeAt(0) - 0x0660))
    .replace(/[\u06f0-\u06f9]/g, (d) => String(d.charCodeAt(0) - 0x06f0))
    .replace(/\D/g, "");
  if (digits.startsWith("00")) digits = digits.slice(2);
  else if (digits.length === 11 && digits.startsWith("01")) digits = "20" + digits.slice(1);
  return digits.length >= 8 && digits.length <= 15 ? `https://wa.me/${digits}` : null;
}

function senderLabel(s: SiteFormSubmission): string {
  return s.payload.name || s.payload.email || "—";
}

function answer(value: SiteFormAnswer["value"]): string {
  if (typeof value === "boolean") return value ? inLang("أيوه", "Yes") : inLang("لأ", "No");
  return typeof value === "string" ? value : inLang(value.ar || value.en || "", value.en || value.ar || "");
}

/** The message, then what the visitor answered in the form's other fields. */
function MessageText({ s }: { s: SiteFormSubmission }) {
  const { message, fields = [] } = s.payload;
  return (
    <>
      {message && <bdi className="block">{message}</bdi>}
      {fields.map((f) => (
        <span key={f.id} className="block">
          <span className="text-muted-foreground">{inLang(f.label.ar || f.label.en || "", f.label.en || f.label.ar || "")}: </span>
          <bdi>{answer(f.value)}</bdi>
        </span>
      ))}
    </>
  );
}

export default function WebsiteSubmissions({ apiBase }: { apiBase: string }) {
  useUILang();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [savingId, setSavingId] = useState<string | null>(null);
  const api = createSiteFormsClient({ baseUrl: apiBase });
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["website", "messages", { unreadOnly }], queryFn: () => api.listSubmissions(unreadOnly), ...LIVE });
  const submissions = list.data?.submissions;
  const status = listStatus(list);

  const markRead = async (s: SiteFormSubmission) => {
    if (s.read_at) return;
    setSavingId(s.id);
    try {
      const out = await api.markRead(s.id);
      // In both lists; the unread one drops it at its next refresh, not under the reader's hand.
      qc.setQueriesData<SiteFormSubmissionsList>({ queryKey: ["website", "messages"] }, (old) => old && {
        submissions: old.submissions.map((x) => (x.id === s.id ? { ...x, read_at: out.read_at } : x)),
      });
      void qc.invalidateQueries({ queryKey: WAITING });
    } catch {
      // Keep the visible state; the next refresh reconciles.
    } finally {
      setSavingId(null);
    }
  };

  return (
    <section aria-label={t("رسائل الموقع")} className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">{t("الرسائل")}</h2>
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant={unreadOnly ? "secondary" : "ghost"}
            size="sm"
            onClick={() => setUnreadOnly((v) => !v)}
          >
            {t("غير المقروءة بس")}
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => void list.refetch()}
            disabled={list.isFetching}
          >
            <RefreshCw data-icon="inline-start" />
            {t("تحديث")}
          </Button>
        </div>
      </div>
      <ListState
        status={status}
        isEmpty={status === "ready" && !submissions?.length}
        onRetry={() => void list.refetch()}
        emptyTitle={t("لسه مفيش رسائل")}
        emptyDescription={t("أول ما زائر يبعت من فورم التواصل في صفحة منشورة، رسالته هتظهر هنا.")}
      >
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("المرسل")}</TableHead>
              <TableHead className="hidden sm:table-cell">{inLang("الرسالة", "Message")}</TableHead>
              <TableHead className="hidden sm:table-cell">{t("الصفحة")}</TableHead>
              <TableHead className="hidden sm:table-cell">{t("التاريخ")}</TableHead>
              <TableHead className="text-end">{t("الحالة")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {(submissions ?? []).map((s) => (
              <TableRow key={s.id}>
                <TableCell className="whitespace-normal">
                  <div className="flex flex-col">
                    <span>{senderLabel(s)}</span>
                    {s.payload.name && s.payload.email && (
                      <span className="text-muted-foreground text-sm">
                        <bdi dir="ltr">{s.payload.email}</bdi>
                      </span>
                    )}
                    {s.payload.phone && (
                      <span className="text-muted-foreground text-sm">
                        <bdi dir="ltr">{s.payload.phone}</bdi>
                        {whatsappHref(s.payload.phone) && (
                          <>
                            {" · "}
                            <a
                              href={whatsappHref(s.payload.phone)!}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="underline"
                            >
                              {t("واتساب")}
                            </a>
                          </>
                        )}
                      </span>
                    )}
                    {/* On a phone the message, its page and its date are read here: the button stays in view. */}
                    <span className="mt-1 whitespace-pre-wrap sm:hidden"><MessageText s={s} /></span>
                    <span className="text-muted-foreground mt-1 text-xs sm:hidden">
                      {orderDate(s.created_at)}{s.page_slug && <> · <bdi dir="ltr">/{s.page_slug}</bdi></>}
                    </span>
                  </div>
                </TableCell>
                <TableCell className="hidden max-w-md whitespace-pre-wrap sm:table-cell"><MessageText s={s} /></TableCell>
                <TableCell dir="ltr" className="hidden sm:table-cell">{s.page_slug ? `/${s.page_slug}` : "—"}</TableCell>
                <TableCell className="hidden sm:table-cell">{orderDate(s.created_at)}</TableCell>
                <TableCell className="text-end">
                  {s.read_at ? (
                    <Badge variant="secondary">{t("مقروءة")}</Badge>
                  ) : (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={savingId === s.id}
                      onClick={() => void markRead(s)}
                      aria-label={tf("تحديد رسالة {sender} كمقروءة", { sender: senderLabel(s) })}
                    >
                      {t("تحديد كمقروءة")}
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </ListState>
    </section>
  );
}
