import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileText, Printer , FileDown } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { api } from "@/lib/api";
import { BranchNote } from "@app/components/BranchNote";
import { printDocument } from "@app/lib/documents";
import { DOCUMENT_KINDS } from "@/lib/documentKinds";
import { dateTime } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import {Card, Empty, ErrorBox, Input, Select} from "@/components/ui";
import "../archiveStrings";

interface Doc {
  id: string; doc_number: string; doc_type: string; created_at: string;
  summary?: string | null;
}

export default function ArchivePage() {
  const { t, en } = useErpText({ "النوع": "Kind" });
  const named = (kind: string) => DOCUMENT_KINDS[kind]?.[en ? "en" : "ar"] ?? t("مستند");
  const [docType, setDocType] = useState("");
  const [search, setSearch] = useState("");

  const q = useQuery({
    queryKey: ["archive", docType, search],
    queryFn: () => api.get<Doc[]>("/archive", { doc_type: docType || undefined, search: search || undefined, limit: 60 }),
  });

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">{t("الأرشيف")}</h1>
        <BranchNote />
      </div>
      <Card className="flex flex-col gap-3 p-3 sm:flex-row">
        <Select className="max-lg:h-11 pointer-coarse:h-11 sm:w-auto sm:flex-none" aria-label={t("النوع")} value={docType} onChange={(e) => setDocType(e.target.value)}>
          <option value="">{t("كل الأنواع")}</option>
          {Object.keys(DOCUMENT_KINDS).map((kind) => <option key={kind} value={kind}>{named(kind)}</option>)}
        </Select>
        <Input className="max-lg:h-11 pointer-coarse:h-11" placeholder={t("ابحث برقم المستند…")} value={search} onChange={(e) => setSearch(e.target.value)} />
      </Card>

      {q.isLoading ? (
        <div className="flex flex-col gap-2" aria-busy="true" aria-label={t("جارٍ التحميل")}>
            <Skeleton className="h-10 w-full" />
            {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
          </div>
      ) : q.isError ? (
        <ErrorBox message={(q.error as Error).message} onRetry={() => q.refetch()} />
      ) : !q.data?.length ? (
        <Empty text={t("لا توجد مستندات مطابقة")} hint={docType || search ? t("جرّب رقم تاني أو نوع تاني.") : t("كل عملية بيع أو شراء أو صرف تؤرشف تلقائياً")} />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                <th className="p-3 text-start">{t("المستند")}</th>
                <th className="hidden p-3 text-start sm:table-cell">{t("النوع")}</th>
                <th className="hidden p-3 text-start sm:table-cell">{t("التاريخ")}</th>
                <th className="p-3 text-start"></th>
              </tr>
            </thead>
            <tbody>
              {q.data.map((d) => (
                <tr key={d.id} className="border-b border-line/60 last:border-0 hover:bg-elevated">
                  <td className="w-full max-w-0 p-3">
                    <span className="block truncate font-bold"><bdi dir="ltr" className="num">{d.doc_number}</bdi></span>
                    <span className="block text-xs text-muted-foreground sm:hidden">{named(d.doc_type)}<br />{dateTime(d.created_at)}</span>
                  </td>
                  <td className="hidden p-3 whitespace-nowrap sm:table-cell">
                    <span className="inline-flex items-center gap-1.5 text-muted">
                      <FileText size={16} />
                      {named(d.doc_type)}
                    </span>
                  </td>
                  <td className="hidden p-3 text-xs whitespace-nowrap text-muted sm:table-cell">{dateTime(d.created_at)}</td>
                  <td className="p-3">
                    <div className="flex gap-1">
                      <button
                        onClick={() => printDocument(`/print/archive/${d.id}`)}
                        className="grid size-8 place-items-center rounded-md text-muted-foreground transition max-lg:size-11 pointer-coarse:size-11 hover:bg-accent hover:text-accent-foreground"
                        aria-label={t("طباعة")}
                      ><Printer size={16} /></button>
                      <button
                        onClick={() => printDocument(`/print/pdf/archive/${d.id}`)}
                        className="grid size-8 place-items-center rounded-md text-muted-foreground transition max-lg:size-11 pointer-coarse:size-11 hover:bg-accent hover:text-accent-foreground"
                        aria-label="PDF"
                      ><FileDown size={16} /></button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
