import { useEffect, useState } from "react";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Textarea } from "@/components/kit/textarea";
import { t } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { PAPERS, type ReceiptSettings, type RepairsClient } from "../api";

const PAPER_LABELS: Record<ReceiptSettings["paper"], string> = {
  "80mm": "رول 80 مم",
  "58mm": "رول 58 مم",
  A5: "ورقة A5",
  A4: "ورقة A4",
};

/** The intake receipt's conditions, in the shop's own words, and the paper it prints on. */
export default function ReceiptSettingsDialog({ open, api, onClose }: { open: boolean; api: RepairsClient; onClose: () => void }) {
  const dir = useUILang() === "en" ? "ltr" : "rtl";
  const [value, setValue] = useState<ReceiptSettings | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!open) return;
    setValue(null);
    setError("");
    api.receiptSettings().then(setValue, () => setError(t("مقدرناش نجيب إعدادات الإيصال.")));
  }, [open, api]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!value || busy) return;
    setBusy(true);
    setError("");
    try {
      await api.saveReceiptSettings(value);
      onClose();
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : t("مقدرناش نحفظ إعدادات الإيصال."));
    } finally {
      setBusy(false);
    }
  };

  const terms = (key: "terms" | "terms_en", label: string, lang: "ar" | "en") => value && (
    <label className="flex flex-col gap-1.5 text-sm" htmlFor={`receipt-${key}`}>
      <span>{t(label)}</span>
      <Textarea id={`receipt-${key}`} rows={4} maxLength={3000} dir={lang === "en" ? "ltr" : "rtl"} value={value[key]}
        onChange={(e) => setValue({ ...value, [key]: e.target.value })} />
    </label>
  );
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent dir={dir} className="max-h-[90vh] overflow-y-auto text-start sm:max-w-md">
        <form onSubmit={save} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>{t("إيصال الاستلام")}</DialogTitle>
            <DialogDescription className="text-start">
              {t("الورقة اللي العميل بياخدها لما يسيب جهازه، ولما يستلمه. بتتطبع عليها كل بيانات الجهاز ما عدا الحقول السرية زي الباسورد.")}
            </DialogDescription>
          </DialogHeader>
          {value && (
            <>
              {terms("terms", "شروطك (بتتطبع زي ما تكتبها)", "ar")}
              {terms("terms_en", "الشروط بالإنجليزي (اختياري)", "en")}
              <fieldset className="flex flex-col gap-2">
                <legend className="mb-1 text-sm">{t("مقاس الورق")}</legend>
                <div className="grid grid-cols-2 gap-2">
                  {PAPERS.map((p) => (
                    <label key={p} className="repairs-choice" data-selected={value.paper === p ? "true" : "false"}>
                      <input type="radio" name="receipt-paper" value={p} checked={value.paper === p} onChange={() => setValue({ ...value, paper: p })} />
                      <span>{t(PAPER_LABELS[p])}</span>
                    </label>
                  ))}
                </div>
                <p className="m-0 text-xs text-muted-foreground">{t("مقاس الرول واحد لكل إيصالات المحل، ومنها إيصال الكاشير.")}</p>
              </fieldset>
            </>
          )}
          {error && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>{t("إلغاء")}</Button>
            <Button type="submit" disabled={!value || busy}>{t(busy ? "جارٍ الحفظ..." : "احفظ الإيصال")}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
