import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Printer } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Skeleton } from "@/components/kit/skeleton";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { Desk, Paper, Ways } from "@app/framework/settings/Paper";
import { Choices } from "@app/framework/settings/SettingRow";

addErpStrings({
  "الطابعة والورق": "Printer and paper",
  "عرض الورق اللي في الطابعة، لكل إيصالات المحل.": "The width of the paper in the printer, for every receipt of the shop.",
  "الورق ماتحمّلش.": "The paper settings didn't load.",
  "اطبع تجربة": "Print a test",
  "احفظ": "Save",
  "بنحفظ…": "Saving…",
  "اتحفظ": "Saved",
  "ماتحفظش. جرّب تاني.": "It wasn't saved. Try again.",
  "جرّب تاني": "Try again",
  "لغة المعاينة": "Preview language",
  "إيصال البيع": "Sale receipt",
  "الكلام اللي على الإيصال وباقي إعدادات الطباعة": "The words on the receipt, and the other printing settings",
});

type RollWidth = "80mm" | "58mm";
const PATH = "/sales/receipt/paper";
const ROLLS = [
  { value: "80mm" as const, label: "80 مم", label_en: "80 mm", help: "طابعات الكاشير المكتبية", help_en: "Desktop till printers", mm: 80 },
  { value: "58mm" as const, label: "58 مم", label_en: "58 mm", help: "الطابعات الصغيرة والمحمولة", help_en: "Small and portable printers", mm: 58 },
];

/** F10 at the till: the roll in the printer, and the receipt on it. What the receipt says is in Settings. */
export function ThermalReceiptSettingsModal({ isOpen, onClose }: { isOpen: boolean; onClose: () => void }) {
  return (
    <Dialog open={isOpen} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="max-h-[92dvh] overflow-auto sm:max-w-[46rem]"><RollForm onClose={onClose} /></DialogContent>
    </Dialog>
  );
}

function RollForm({ onClose }: { onClose: () => void }) {
  const { t, en } = useErpText();
  const { tenantTo } = useTenantNav();
  const qc = useQueryClient();
  const manage = useAuth((s) => s.can)("settings");
  const [picked, setPicked] = useState<RollWidth | null>(null);
  const [lang, setLang] = useState<"ar" | "en">(en ? "en" : "ar");
  const print = useRef<(() => void) | null>(null);
  // The receipt itself, as the server prints it on that roll.
  const drawn = useQuery({
    queryKey: ["receipt-paper", picked, lang],
    queryFn: () => api.get<{ width: RollWidth; html: string }>(`${PATH}?lang=${lang}${picked ? `&width=${picked}` : ""}`),
    placeholderData: keepPreviousData, staleTime: 0, gcTime: 0,
  });
  const width = picked ?? drawn.data?.width;
  const [page, setPage] = useState<{ html: string; width: number } | null>(null);
  useEffect(() => { if (drawn.data) setPage({ html: drawn.data.html, width: parseInt(drawn.data.width, 10) }); }, [drawn.data]);
  const save = useMutation({
    mutationFn: () => api.put(PATH, { width }),
    onSuccess: () => { toast.success(t("اتحفظ")); void qc.invalidateQueries({ queryKey: ["settings-pages"] }); onClose(); },
  });

  return (
    <>
      <DialogHeader>
        <DialogTitle>{t("الطابعة والورق")}</DialogTitle>
        <DialogDescription>{t("عرض الورق اللي في الطابعة، لكل إيصالات المحل.")}</DialogDescription>
      </DialogHeader>
      {drawn.isError && !page ? (
        <p role="alert" className="flex flex-wrap items-center gap-3 py-6 text-destructive-ink">{t("الورق ماتحمّلش.")}<Button variant="outline" className="h-11 md:h-10" onClick={() => void drawn.refetch()}>{t("جرّب تاني")}</Button></p>
      ) : (
        <div className="grid items-start gap-5 md:grid-cols-[minmax(0,1fr)_21.5rem]">
          <div className="space-y-4">
            <div role="radiogroup" aria-label={t("الطابعة والورق")}>
              {width ? <Choices options={ROLLS} value={width} onChange={setPicked} /> : <Skeleton className="h-20 w-full" />}
            </div>
            {manage && <Link to={tenantTo("/settings/receipts")} onClick={onClose} className="inline-block py-2 text-primary underline underline-offset-3">{t("الكلام اللي على الإيصال وباقي إعدادات الطباعة")}</Link>}
          </div>
          <div>
            <div className="mb-3 flex items-center justify-between gap-2">
              <Ways label={t("لغة المعاينة")} value={lang} onChange={setLang} ways={[{ value: "ar", label: "عربي", lang: "ar" }, { value: "en", label: "English", lang: "en" }]} />
              <Button variant="outline" className="h-11 md:h-9" disabled={!page} onClick={() => print.current?.()}><Printer aria-hidden />{t("اطبع تجربة")}</Button>
            </div>
            <Desk className="max-h-[52dvh]">{page ? <Paper page={page} title={t("إيصال البيع")} max={300} printing={print} /> : <Skeleton className="h-80 w-[300px] rounded-none" />}</Desk>
          </div>
        </div>
      )}
      <div className="flex flex-wrap items-center justify-end gap-3">
        {save.isError && <p role="alert" className="me-auto text-destructive-ink">{(save.error as Error).message || t("ماتحفظش. جرّب تاني.")}</p>}
        <Button className="h-11 min-w-28 max-sm:w-full md:h-10" disabled={!width || save.isPending} onClick={() => save.mutate()}>{save.isPending ? t("بنحفظ…") : t("احفظ")}</Button>
      </div>
    </>
  );
}
