import { useEffect, useRef, useState } from "react";
import { Printer, Receipt, Check, Sliders, X, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import { sound } from "@/lib/sound";
import { Button } from "@/components/ui";
import { useI18nStore } from "@/i18n";

interface ThermalReceiptSettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
}

type PaperWidth = "80mm" | "58mm";
interface PrinterConfig {
  paper_width: PaperWidth;
  header_note: string | null;
  footer_note: string | null;
  footer_suggestion?: string;
  [other: string]: unknown;
}

const PAPERS: { width: PaperWidth; label: string; hint: string }[] = [
  { width: "80mm", label: "80 مم", hint: "طابعات الكاشير المكتبية." },
  { width: "58mm", label: "58 مم", hint: "الطابعات الصغيرة والمحمولة." },
];

/** Give the page in `frame` the roll's width and its own length, as a printed receipt does itself. */
function fit(frame: HTMLIFrameElement, width: PaperWidth): void {
  const doc = frame.contentDocument;
  if (!doc?.body) return;
  void doc.fonts?.ready.then(() => measure(frame, doc, width)); // its fonts change how long it is
}

function measure(frame: HTMLIFrameElement, doc: Document, width: PaperWidth): void {
  const px = doc.body.getBoundingClientRect().height;
  frame.style.height = `${Math.ceil(px)}px`;
  const mm = parseInt(width, 10);
  const page = doc.getElementById("page");
  if (page) page.textContent = `@page{size:${mm}mm ${Math.max(Math.ceil((px * 25.4) / 96) + 1, mm + 1)}mm;margin:0}`;
}

export function ThermalReceiptSettingsModal({ isOpen, onClose }: ThermalReceiptSettingsModalProps) {
  const [activeTab, setActiveTab] = useState<"config" | "preview">("config");
  const [config, setConfig] = useState<PrinterConfig | null>(null);
  const [failed, setFailed] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [savedSuccess, setSavedSuccess] = useState(false);
  const [lang, setLang] = useState<"ar" | "en">(() => (useI18nStore.getState().locale === "en" ? "en" : "ar"));
  const [preview, setPreview] = useState("");
  const frame = useRef<HTMLIFrameElement>(null);

  useEffect(() => {
    if (!isOpen) return;
    setConfig(null);
    setFailed("");
    api.get<PrinterConfig>("/modules/pos_hardware/config").then(setConfig, (e: Error) => setFailed(e.message));
  }, [isOpen]);

  // The preview is the receipt itself, laid out by the server from these settings, saved or not.
  useEffect(() => {
    if (!isOpen || activeTab !== "preview" || !config) return;
    let current = true;
    setPreview("");
    api.post<{ html: string }>("/modules/pos_hardware/test-print", { ...config, lang })
      .then((r) => current && setPreview(r.html), (e: Error) => current && setFailed(e.message));
    return () => { current = false; };
  }, [isOpen, activeTab, config, lang]);

  if (!isOpen) return null;

  const paperWidth = config?.paper_width ?? "80mm";
  const change = (part: Partial<PrinterConfig>) => setConfig((c) => (c ? { ...c, ...part } : c));

  const handleSave = async () => {
    if (!config) return;
    setIsSaving(true);
    setFailed("");
    try {
      sound.click();
      await api.put("/modules/pos_hardware/config", config);
      sound.success();
      setSavedSuccess(true);
      setTimeout(() => setSavedSuccess(false), 2500);
    } catch (e) {
      sound.error();
      setFailed((e as Error).message);
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4 animate-in fade-in duration-200">
      <div className="relative w-full max-w-3xl rounded-3xl border border-border bg-card p-6 shadow-2xl flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-border pb-4">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-primary/20 text-primary border border-primary/30">
              <Printer className="h-6 w-6" />
            </div>
            <div>
              <h2 className="text-lg font-bold text-foreground">
                طابعة الإيصالات
              </h2>
              <p className="text-xs text-muted-foreground">
                مقاس ورق الإيصال (80mm / 58mm)، وما يُكتب أعلاه وأسفله
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="rounded-full p-2 text-muted-foreground hover:bg-muted hover:text-foreground transition"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Tab navigation */}
        <div className="flex items-center gap-2 border-b border-border py-3">
          <button
            onClick={() => setActiveTab("config")}
            className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-semibold transition ${
              activeTab === "config"
                ? "bg-primary text-primary-foreground shadow-md"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            }`}
          >
            <Sliders className="h-4 w-4" />
            خيارات الطابعة والورق
          </button>
          <button
            onClick={() => setActiveTab("preview")}
            className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-semibold transition ${
              activeTab === "preview"
                ? "bg-primary text-primary-foreground shadow-md"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            }`}
          >
            <Receipt className="h-4 w-4" />
            معاينة الإيصال الحراري ({paperWidth})
          </button>
        </div>

        {/* Modal Body */}
        <div className="flex-1 overflow-y-auto py-4 space-y-6">
          {!config ? (
            <div className="flex flex-col items-center justify-center py-12 gap-3 text-muted-foreground">
              <RefreshCw className="h-6 w-6 animate-spin text-primary" />
              <span>جارٍ تحميل الإعدادات…</span>
            </div>
          ) : activeTab === "config" ? (
            <div className="space-y-6">
              <div role="group" aria-labelledby="receipt-paper">
                <p id="receipt-paper" className="mb-3 text-sm font-semibold text-foreground">مقاس ورق الطابعة</p>
                <div className="grid grid-cols-2 gap-4">
                  {PAPERS.map((paper) => (
                    <button
                      key={paper.width}
                      type="button"
                      aria-pressed={paperWidth === paper.width}
                      onClick={() => change({ paper_width: paper.width })}
                      className={`flex flex-col gap-2 rounded-2xl border-2 p-4 text-start transition ${
                        paperWidth === paper.width ? "border-primary bg-primary/10" : "border-border hover:border-primary/40"
                      }`}
                    >
                      <span className="flex items-center justify-between gap-2 font-bold text-foreground">
                        {paper.label}
                        {paperWidth === paper.width && <Check className="h-4 w-4 text-primary" aria-hidden />}
                      </span>
                      <span className="text-xs text-muted-foreground">{paper.hint}</span>
                    </button>
                  ))}
                </div>
              </div>

              {/* Text customizers */}
              <div className="space-y-4">
                <div>
                  <label htmlFor="receipt-header" className="block text-xs font-semibold text-muted-foreground mb-1">
                    سطر أعلى الإيصال
                  </label>
                  <input
                    id="receipt-header"
                    type="text"
                    maxLength={500}
                    value={config.header_note ?? ""}
                    onChange={(e) => change({ header_note: e.target.value })}
                    className="w-full rounded-xl border border-border bg-background px-4 py-2.5 text-sm text-foreground focus:border-primary focus:outline-none"
                    placeholder="مثال: أهلاً وسهلاً بكم في متجرنا"
                  />
                </div>

                <div>
                  <label htmlFor="receipt-footer" className="block text-xs font-semibold text-muted-foreground mb-1">
                    سطر أسفل الإيصال، مثل سياسة الاسترجاع
                  </label>
                  <input
                    id="receipt-footer"
                    type="text"
                    maxLength={500}
                    value={config.footer_note ?? ""}
                    onChange={(e) => change({ footer_note: e.target.value })}
                    className="w-full rounded-xl border border-border bg-background px-4 py-2.5 text-sm text-foreground focus:border-primary focus:outline-none"
                  />
                  {!config.footer_note && config.footer_suggestion && (
                    <button
                      type="button"
                      onClick={() => change({ footer_note: config.footer_suggestion })}
                      className="mt-1.5 min-h-11 w-full rounded-xl border border-dashed border-border px-4 py-2 text-start text-xs text-muted-foreground transition hover:border-primary hover:text-foreground"
                    >
                      استخدم جملة جاهزة: «{config.footer_suggestion}»
                    </button>
                  )}
                </div>
              </div>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-4 py-2">
              <div className="flex items-center gap-1 rounded-xl border border-border p-1" role="group" aria-label="لغة الإيصال">
                {(["ar", "en"] as const).map((l) => (
                  <button key={l} type="button" aria-pressed={lang === l} onClick={() => setLang(l)}
                          className={`rounded-lg px-3 py-1 text-xs font-semibold transition ${lang === l ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"}`}>
                    {l === "ar" ? "العربية" : "English"}
                  </button>
                ))}
              </div>
              {preview ? (
                <iframe
                  ref={frame}
                  title={`معاينة الإيصال ${paperWidth}`}
                  srcDoc={preview}
                  onLoad={(e) => fit(e.currentTarget, paperWidth)}
                  style={{ width: paperWidth }}
                  className="box-content max-w-full shrink-0 border border-border bg-white shadow-lg"
                />
              ) : (
                <RefreshCw className="my-16 h-6 w-6 animate-spin text-primary" aria-label="جارٍ تجهيز المعاينة" />
              )}
              <p className="text-center text-xs text-muted-foreground">بعرض الورق الفعلي، وبلغة شاشة الكاشير عند الطباعة.</p>
            </div>
          )}
        </div>

        {failed && <p role="alert" className="pt-3 text-sm font-semibold text-destructive-ink">{failed}</p>}

        {/* Footer actions */}
        <div className="flex items-center justify-between border-t border-border pt-4">
          <div className="flex items-center gap-2">
            {activeTab === "preview" && (
              <Button variant="outline" disabled={!preview} className="gap-2"
                      onClick={() => { sound.click(); frame.current?.contentWindow?.print(); }}>
                <Printer className="h-4 w-4 text-primary" />
                طباعة تجريبية
              </Button>
            )}
            {savedSuccess && (
              <span className="flex items-center gap-1.5 text-xs text-emerald-400 font-semibold animate-in fade-in">
                <Check className="h-4 w-4" />
                تم حفظ الإعدادات
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={onClose} className="text-muted-foreground">
              إغلاق
            </Button>
            <Button onClick={handleSave} disabled={isSaving || !config} className="gap-2 bg-primary">
              {isSaving ? <RefreshCw className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />}
              حفظ الإعدادات
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
