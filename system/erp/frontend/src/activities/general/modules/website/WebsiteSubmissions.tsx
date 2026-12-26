/**
 * Website tab form-submissions inbox: messages visitors send through published
 * contact-form blocks. Read surface over /site/forms; the only action is
 * marking a message read. Unread messages show a badge until marked.
 */
import { useCallback, useEffect, useState } from "react";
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
import { getUILang, useUILang } from "@app/platform/site/studio/uiStrings";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { createSiteFormsClient, type SiteFormSubmission } from "./siteForms";
import { inLang } from "./websiteStrings";

function submissionDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString(getUILang() === "en" ? "en-GB" : "ar-EG-u-nu-latn",
    { dateStyle: "medium", timeStyle: "short", timeZone: "Africa/Cairo" });
}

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

export default function WebsiteSubmissions({ apiBase }: { apiBase: string }) {
  useUILang();
  const [submissions, setSubmissions] = useState<SiteFormSubmission[] | null>(null);
  const [status, setStatus] = useState<"loading" | "error" | "ready">("loading");
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [savingId, setSavingId] = useState<string | null>(null);
  const api = createSiteFormsClient({ baseUrl: apiBase });

  const load = useCallback(async () => {
    setStatus("loading");
    try {
      const out = await api.listSubmissions(unreadOnly);
      setSubmissions(out.submissions);
      setStatus("ready");
    } catch {
      setSubmissions(null);
      setStatus("error");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiBase, unreadOnly]);

  useEffect(() => {
    void load();
  }, [load]);

  const markRead = async (s: SiteFormSubmission) => {
    if (s.read_at) return;
    setSavingId(s.id);
    try {
      const out = await api.markRead(s.id);
      setSubmissions((prev) => (prev ?? []).map((x) => (x.id === s.id ? { ...x, read_at: out.read_at } : x)));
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
            onClick={() => void load()}
            disabled={status === "loading"}
          >
            <RefreshCw data-icon="inline-start" />
            {t("تحديث")}
          </Button>
        </div>
      </div>
      <ListState
        status={status}
        isEmpty={status === "ready" && !submissions?.length}
        onRetry={() => void load()}
        emptyTitle={t("لسه مفيش رسائل")}
        emptyDescription={t("أول ما زائر يبعت من فورم التواصل في صفحة منشورة، رسالته هتظهر هنا.")}
      >
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("المرسل")}</TableHead>
              <TableHead>{inLang("الرسالة", "Message")}</TableHead>
              <TableHead>{t("الصفحة")}</TableHead>
              <TableHead>{t("التاريخ")}</TableHead>
              <TableHead className="text-end">{t("الحالة")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {(submissions ?? []).map((s) => (
              <TableRow key={s.id}>
                <TableCell>
                  <div className="flex flex-col">
                    <span>{senderLabel(s)}</span>
                    {s.payload.name && s.payload.email && (
                      <span className="text-muted-foreground text-sm" dir="ltr">
                        {s.payload.email}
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
                  </div>
                </TableCell>
                <TableCell className="max-w-md">
                  <span className="line-clamp-2 whitespace-pre-wrap">{s.payload.message ?? ""}</span>
                </TableCell>
                <TableCell dir="ltr">{s.page_slug ? `/${s.page_slug}` : "—"}</TableCell>
                <TableCell>{submissionDate(s.created_at)}</TableCell>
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
