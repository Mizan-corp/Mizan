// «جهّز محلك»: a new shop's first steps on the home screen. The server ticks them from what the shop
// has really done (platform/tenancy/first_steps.py) and says when the list is no longer needed.
import { useState } from "react";
import { Check } from "lucide-react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { useTranslation } from "@/i18n";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { ThermalReceiptSettingsModal } from "@app/activities/general/modules/pos/components/ThermalReceiptSettingsModal";
import { firstStep } from "@app/framework/registry";
import { useTenantNav } from "@app/lib/tenant";

export interface FirstStepsStatus {
  show: boolean;
  /** The shop's own, or a module's ("<module>.<step>"), whose words are in its index.ts. */
  steps: { id: string; done: boolean }[];
  /** What the activity calls the list; the shop's words without one. */
  title?: { title: string; title_en: string } | null;
  products: number;
  shift_open: boolean;
}
const KEY = ["first-steps"];

export function FirstSteps() {
  const { locale } = useTranslation();
  const L = (ar: string, en: string) => (locale === "en" ? en : ar);
  const manage = useAuth((s) => s.can)("settings");
  const { tenantTo } = useTenantNav();
  const qc = useQueryClient();
  const [printer, setPrinter] = useState(false);
  // Read again on every visit to the home screen: the steps are done on the others.
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<FirstStepsStatus>("/platform/first-steps"), enabled: manage, staleTime: 0 });
  const hide = useMutation({
    mutationFn: () => api.post("/platform/first-steps/hide", {}),
    onSuccess: () => qc.setQueryData<FirstStepsStatus>(KEY, (s) => s && { ...s, show: false }),
  });
  if (!manage || !q.data?.show) return null;

  const { shift_open } = q.data;
  const shop: Record<string, { title: string; hint: string; action: string; to?: string }> = {
    product: { title: L("ضيف أول صنف", "Add your first product"), action: L("ضيف صنف", "Add a product"), to: "/products",
      hint: L("واحد واحد، أو كلهم من ملف Excel.", "One at a time, or all of them from an Excel file.") },
    printer: { title: L("جهّز طابعة الفواتير", "Set up the receipt printer"), action: L("جهّز الطابعة", "Set up"),
      hint: L("اختار مقاس الورق واطبع فاتورة تجربة.", "Pick the paper size and print a test receipt.") },
    sale: shift_open
      ? { title: L("اعمل أول بيعة", "Make your first sale"), action: L("ابدأ البيع", "Start selling"), to: "/pos",
          hint: L("الوردية مفتوحة، والكاشير جاهز.", "A shift is open and the till is ready.") }
      : { title: L("اعمل أول بيعة", "Make your first sale"), action: L("افتح وردية", "Open a shift"), to: "/shifts",
          hint: L("افتح وردية الأول، وبعدها بيع من الكاشير.", "Open a shift first, then sell from the till.") },
    repair: { title: L("استلم أول جهاز", "Take in your first device"), action: L("استلم جهاز", "Take in a device"), to: "/repairs?new=1",
      hint: L("اكتب العطل ورقم العميل، واطبع إيصال الاستلام.", "Write the fault and the customer's number, and print the receipt.") },
    website: { title: L("شغّل موقعك", "Switch your website on"), action: L("افتح «الموقع»", "Open Website"), to: "/website",
      hint: L("موقع لمحلك بأصنافك وأسعارك.", "A website with your products and prices.") },
  };
  const steps = q.data.steps.flatMap((s) => {
    const given = firstStep(s.id);
    const words = given ? { title: L(given.title, given.title_en), hint: L(given.hint, given.hint_en), action: L(given.action, given.action_en), to: given.to } : shop[s.id];
    return words ? [{ ...s, words }] : [];
  });
  const next = steps.find((s) => !s.done)?.id;
  const done = steps.filter((s) => s.done).length;

  return (
    <section aria-labelledby="first-steps" className="overflow-hidden rounded-2xl border border-border bg-card shadow-xs">
      <div className="flex items-start justify-between gap-3 px-4 py-4 sm:px-5">
        <div>
          <h2 id="first-steps" className="text-base font-bold text-foreground">{q.data.title ? L(q.data.title.title, q.data.title.title_en) : L("جهّز محلك", "Set up your shop")}</h2>
          <p className="mt-0.5 text-sm text-muted-foreground">{L(`خلصت ${done} من ${steps.length}`, `${done} of ${steps.length} done`)}</p>
        </div>
        <Button variant="ghost" size="sm" onClick={() => hide.mutate()} disabled={hide.isPending}>{L("اخفيها", "Hide")}</Button>
      </div>
      <ol className="m-0 list-none p-0">
        {steps.map((s, i) => {
          const w = s.words;
          const look = s.id === next ? "default" : "outline";
          return (
            <li key={s.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-border px-4 py-3.5 sm:px-5">
              <span className={cn("grid size-7 shrink-0 place-items-center rounded-full border-2 text-xs font-bold",
                s.done ? "border-success bg-success text-success-foreground" : "border-border text-foreground")}>
                {s.done ? <Check aria-hidden="true" className="size-4" /> : i + 1}
              </span>
              <div className="min-w-0 flex-1 basis-40">
                <p className={cn("text-sm font-semibold", s.done ? "text-muted-foreground" : "text-foreground")}>
                  {w.title}
                  {s.done && <span className="sr-only"> ({L("تم", "done")})</span>}
                </p>
                {!s.done && <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">{w.hint}</p>}
              </div>
              {!s.done && (w.to
                ? <Button size="sm" variant={look} nativeButton={false} render={<Link to={tenantTo(w.to)} />}>{w.action}</Button>
                : <Button size="sm" variant={look} onClick={() => setPrinter(true)}>{w.action}</Button>)}
            </li>
          );
        })}
      </ol>
      <ThermalReceiptSettingsModal isOpen={printer} onClose={() => { setPrinter(false); void qc.invalidateQueries({ queryKey: KEY }); }} />
    </section>
  );
}
