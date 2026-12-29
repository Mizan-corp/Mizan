// Printing barcode labels (inventory/services/labels.py): the label's size, what it says and how many
// for each product. A product with no barcode gets one of the shop's own first, when asked.
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Barcode, Printer } from "lucide-react";
import { api } from "@/lib/api";
import { Button, ErrorBox, Modal, Select, Spinner, useToast } from "@/components/ui";
import { readAmount } from "@/lib/format";
import { AmountInput } from "@app/components/AmountInput";
import { amountProblem } from "@app/lib/amount";
import { printDocument } from "@app/lib/documents";
import { useErpText } from "@app/lib/erpStrings";
import "../inventoryStrings";

/** Products the server takes at a time (services/labels.py); more are printed in parts. */
const PART = 100;
const MAX_LABELS = 2000;

/** The sizes services/labels.py prints, on a roll and on an A4 sheet (with how many a sheet has). */
const ROLLS = ["38x25", "40x30", "50x25", "50x30", "60x40"];
const SHEETS: Record<string, { size: string; count: number }> = {
  "a4-65": { size: "38.1×21.2", count: 65 }, "a4-24": { size: "70×37", count: 24 }, "a4-21": { size: "63.5×38.1", count: 21 },
};

type Info = { id: string; name: string; name_en: string | null; barcode: string | null; sizes: string[] };
type Choice = { size: string; price: boolean; shop: boolean };

const KEY = "mizan.labels";
const FIRST: Choice = { size: "38x25", price: true, shop: true };

/** The label roll belongs to this computer's printer: its choices are kept on it. */
function remembered(): Choice {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<Choice>;
    const known = typeof saved.size === "string" && (ROLLS.includes(saved.size) || saved.size in SHEETS);
    return { size: known ? saved.size! : FIRST.size, price: saved.price !== false, shop: saved.shop !== false };
  } catch {
    return FIRST;
  }
}

/** `items`: the products and how many labels each starts with; null closes it. */
export function LabelsDialog({ items, onClose }: { items: { id: string; copies: number }[] | null; onClose: () => void }) {
  const { t, tf, named, locale, lang: dataLang } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [choice, setChoice] = useState<Choice>(remembered);
  const [labelLang, setLabelLang] = useState<"ar" | "en">(locale === "en" ? "en" : "ar");
  const [start, setStart] = useState("1");
  const [copies, setCopies] = useState<Record<string, string>>({});
  const [part, setPart] = useState(0);
  const parts = Math.ceil((items?.length ?? 0) / PART);
  const ids = (items ?? []).slice(part * PART, (part + 1) * PART).map((i) => i.id);
  const key = ["label-products", ...ids];
  const info = useQuery({
    queryKey: key,
    queryFn: () => api.post<{ items: Info[] }>("/inventory/labels/products", { product_ids: ids }),
    enabled: ids.length > 0,
    staleTime: 0,
  });
  const opened = items?.map((i) => `${i.id}:${i.copies}`).join() ?? "";
  useEffect(() => {
    setCopies(Object.fromEntries((items ?? []).map((i) => [i.id, String(i.copies)])));
    setStart("1");
    setPart(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened]);

  const give = useMutation({
    mutationFn: () => api.post<{ given: number; items: Info[] }>("/inventory/labels/barcodes", { product_ids: rows.map((p) => p.id) }),
    onSuccess: (r) => {
      qc.setQueryData(key, { items: r.items });
      void qc.invalidateQueries({ queryKey: ["products"] });
      void qc.invalidateQueries({ queryKey: ["product"] });
    },
    onError: (e) => toast("error", (e as Error).message),
  });

  const pick = (part: Partial<Choice>) => {
    const next = { ...choice, ...part };
    setChoice(next);
    try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* private window: kept for this one only */ }
  };
  const rows = info.data?.items ?? [];
  const bare = rows.filter((p) => !p.barcode);
  const stopped = info.data ? ids.length - rows.length : 0;
  const fits = (p: Info) => p.sizes.includes(choice.size);
  const wrongCount = (p: Info) => amountProblem(copies[p.id] ?? "", { places: 0 });
  const count = (p: Info) => (fits(p) ? readAmount(copies[p.id], 0)?.toNumber() ?? 0 : 0);
  const total = rows.reduce((sum, p) => sum + count(p), 0);
  const sheet = SHEETS[choice.size];
  const from = sheet ? readAmount(start, 0)?.toNumber() ?? 1 : 1;
  const unread = rows.some((p) => fits(p) && wrongCount(p)) || (!!sheet && !!amountProblem(start, { places: 0, min: 1, max: sheet.count }));

  const print = () => printDocument("/inventory/labels/print", {
    items: rows.filter((p) => count(p) > 0).map((p) => `${p.id}:${count(p)}`).join(","),
    size: choice.size, lang: labelLang, price: String(choice.price), shop: String(choice.shop), start: from,
  });

  return (
    <Modal open={!!items} onClose={onClose} title={t("طباعة ملصقات الباركود")} wide>
      <div className="flex flex-col gap-4 text-sm">
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">{t("مقاس الملصق (مم)")}
            <Select value={choice.size} onChange={(e) => pick({ size: e.target.value })}>
              <optgroup label={t("رول ملصقات")}>
                {ROLLS.map((s) => <option key={s} value={s}>{s.replace("x", "×")}</option>)}
              </optgroup>
              <optgroup label={t("ورق ملصقات A4")}>
                {Object.entries(SHEETS).map(([id, s]) => <option key={id} value={id}>{tf("A4: {n} ملصق ({size})", { n: s.count, size: s.size })}</option>)}
              </optgroup>
            </Select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">{t("لغة الملصق")}
            <Select value={labelLang} onChange={(e) => setLabelLang(e.target.value === "en" ? "en" : "ar")}>
              <option value="ar" lang="ar">عربي</option>
              <option value="en">English</option>
            </Select>
          </label>
          {sheet && (
            <div className="flex flex-col gap-1 text-xs text-muted-foreground"><label htmlFor="labels-start">{t("ابدأ من الملصق رقم")}</label>
              <AmountInput id="labels-start" places={0} min={1} max={sheet.count} dir="ltr" value={start} onChange={setStart} />
            </div>
          )}
        </div>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <label className="flex items-center gap-2">
            <input type="checkbox" className="size-4 accent-primary" checked={choice.price} onChange={(e) => pick({ price: e.target.checked })} /> {t("السعر")}
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" className="size-4 accent-primary" checked={choice.shop} onChange={(e) => pick({ shop: e.target.checked })} /> {t("اسم المحل")}
          </label>
        </div>

        {info.isLoading ? <Spinner /> : info.isError ? (
          <ErrorBox message={(info.error as Error).message} onRetry={() => void info.refetch()} />
        ) : (
          <>
            {bare.length > 0 && (
              <div role="status" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-primary/30 bg-primary/5 p-3">
                <span>{tf("أصناف من غير باركود: {n}. نعمل لها أرقام خاصة بمحلك، والكاشير هيقراها.", { n: bare.length })}</span>
                <Button size="sm" disabled={give.isPending} onClick={() => give.mutate()}>
                  {give.isPending ? <Spinner /> : <Barcode className="size-4" />} {t("اعمل الباركود")}
                </Button>
              </div>
            )}
            {parts > 1 && (
              <label className="flex flex-col gap-1 text-xs text-muted-foreground">{tf("الأصناف {n}: بتتطبع على دفعات", { n: items!.length })}
                <Select value={String(part)} onChange={(e) => setPart(Number(e.target.value))}>
                  {Array.from({ length: parts }, (_, i) => (
                    <option key={i} value={i}>{tf("من {from} لـ {to}", { from: i * PART + 1, to: Math.min((i + 1) * PART, items!.length) })}</option>
                  ))}
                </Select>
              </label>
            )}
            {stopped > 0 && <p role="status" className="m-0 text-xs text-muted-foreground">{tf("أصناف موقوفة مالهاش ملصق: {n}.", { n: stopped })}</p>}
            <ul className="m-0 flex max-h-72 list-none flex-col divide-y divide-border overflow-y-auto rounded-lg border border-border p-0">
              {rows.map((p) => {
                const name = named(p.name, p.name_en);
                return (
                  <li key={p.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
                    <span className="min-w-0 flex-1">
                      <span className="line-clamp-2 break-words font-medium" lang={dataLang(name)}>{name}</span>
                      {p.barcode && <span className="num block text-xs text-muted-foreground" dir="ltr">{p.barcode}</span>}
                      {!p.barcode ? <span className="block text-xs text-muted-foreground">{t("من غير باركود")}</span>
                        : !fits(p) && <span className="block text-xs text-destructive-ink">{t(p.sizes.length ? "الباركود طويل على المقاس ده. اختار مقاس أعرض." : "الباركود ده مينفعش يتطبع: فيه حروف عربي أو طويل زيادة.")}</span>}
                    </span>
                    <AmountInput quiet places={0} dir="ltr" className="w-20" aria-label={tf("عدد ملصقات {name}", { name })} disabled={!fits(p)}
                      value={fits(p) ? copies[p.id] ?? "" : ""} onChange={(typed) => setCopies((now) => ({ ...now, [p.id]: typed }))} />
                    {fits(p) && wrongCount(p) && <p role="alert" className="basis-full text-xs text-destructive-ink">{t(wrongCount(p)!)}</p>}
                  </li>
                );
              })}
            </ul>
          </>
        )}
        <p className="m-0 text-xs text-muted-foreground">
          {t(sheet ? "في نافذة الطباعة اختار ورق A4 ومقياس 100%، من غير هوامش." : "في نافذة الطباعة اختار طابعة الملصقات ومقاس الورق نفسه، من غير هوامش.")}
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <Button disabled={!total || unread || total > MAX_LABELS} onClick={() => void print()}>
            <Printer className="size-4" /> {tf("اطبع الملصقات ({n})", { n: total })}
          </Button>
          {total > MAX_LABELS && <span role="alert" className="text-xs text-destructive-ink">{tf("الحد الأقصى {n} ملصق في المرة", { n: MAX_LABELS })}</span>}
        </div>
      </div>
    </Modal>
  );
}
