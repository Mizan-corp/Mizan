// «ابعتها واتساب»: the ready message about an invoice or a quotation (sales/services/messages.py). The
// person sends it and attaches the PDF: a document has no public link to put in the message.
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api } from "@/lib/api";
import { Button, ErrorBox, Modal, Spinner } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import CustomerMessages, { type MessageLang } from "@app/components/CustomerMessages";
import { addErpStrings, erpText, useErpText } from "@app/lib/erpStrings";
import { syncUILang } from "@app/platform/site/studio/uiStrings";
import type { SaleRow } from "../api";

addErpStrings({
  "ابعت {n} واتساب": "Send {n} on WhatsApp",
  "الفاتورة": "The invoice",
  "عرض السعر": "The quotation",
  "رسالة عامة": "General message",
  "لغة الرسالة": "Message language",
  "العميل مالوش رقم واتساب كامل هنا. اختار المحادثة بنفسك في واتساب.": "There is no complete WhatsApp number for this customer here. Choose the chat yourself in WhatsApp.",
  "نزّل ملف PDF": "Download the PDF",
  "نزّل الملف وأرفقه في المحادثة: الرسالة مش بتبعته لوحدها.": "Download the file and attach it in the chat: the message doesn’t send it by itself.",
});

type Sale = Pick<SaleRow, "id" | "invoice_number">;
type Messages = { whatsapp: string | null; lang: MessageLang; suggested: string; items: { id: "invoice" | "quotation" | "general"; text: string; text_en: string }[] };
const LABELS = { invoice: "الفاتورة", quotation: "عرض السعر", general: "رسالة عامة" };

export function InvoiceMessageDialog({ sale, onClose, onPdf }: { sale: Sale | null; onClose: () => void; onPdf: (sale: Sale) => void }) {
  const { t, tf } = useErpText();
  // The message picker speaks the Studio's language, which follows the ERP's here.
  const locale = useI18nStore((s) => s.locale);
  useEffect(() => { syncUILang(locale); }, [locale]);
  const [lang, setLang] = useState<MessageLang | null>(null);
  useEffect(() => { setLang(null); }, [sale?.id]);
  const query = useQuery({
    queryKey: ["invoice-messages", sale?.id],
    queryFn: () => api.get<Messages>(`/invoices/${sale!.id}/messages`),
    enabled: !!sale,
  });
  const m = query.data;
  return (
    <Modal open={!!sale} onClose={onClose} title={tf("ابعت {n} واتساب", { n: sale?.invoice_number ?? "" })}>
      {query.isError ? <ErrorBox message={(query.error as Error).message} onRetry={() => void query.refetch()} /> : !m || !sale ? <Spinner /> : (
        <div className="flex flex-col gap-3 text-sm">
          <CustomerMessages messages={{ ...m, items: m.items.map((i) => ({ ...i, name: LABELS[i.id], name_en: erpText("en", LABELS[i.id]) })) }} lang={lang ?? m.lang} onLang={setLang}
            langLabel={t("لغة الرسالة")} noNumber={t("العميل مالوش رقم واتساب كامل هنا. اختار المحادثة بنفسك في واتساب.")} anyChat>
            <Button variant="outline" className="pointer-coarse:h-11" onClick={() => onPdf(sale)}><Download className="size-4" /> {t("نزّل ملف PDF")}</Button>
          </CustomerMessages>
          <p className="m-0 text-xs text-muted-foreground">{t("نزّل الملف وأرفقه في المحادثة: الرسالة مش بتبعته لوحدها.")}</p>
        </div>
      )}
    </Modal>
  );
}
