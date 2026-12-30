// Starting a count: the branch, what to count (the smallest shelf first), and what to do before.
import { useState } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import { ShoppingBag, Truck } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Switch } from "@/components/kit/switch";
import { cn } from "@/lib/utils";
import { useBranch } from "@app/components/AppShell";
import { useTenantNav } from "@app/lib/tenant";
import { NoBranch } from "../components/NoBranch";
import { type Scope, useOverview } from "./api";
import { Failed, FOOT, Head, PAD, PAGE, Panel, TAP, Waiting } from "./parts";
import { countUrl, HOME, smallest, useStart } from "./StocktakesPage";
import { useWords } from "./words";
import { OnTheirWay } from "../transfers/OnTheirWay";

interface Part { key: string; label: string; shelf: string; left: number; body: { scope: Scope; category_id?: string; shelf?: string } }

export default function StartPage() {
  const { t, items, named, shelf } = useWords();
  const { tenantTo } = useTenantNav();
  const [query] = useSearchParams();
  const { warehouses, branchId, setBranchId, noBranch } = useBranch();
  const overview = useOverview(branchId);
  const { busy, begin } = useStart();
  const [choice, setChoice] = useState<{ scope: "part" | "uncounted" | "all"; part?: string } | null>(null);
  const [show, setShow] = useState(false);
  const o = overview.data;
  if (overview.isError && !o) return <Failed back={HOME} title={t("الجرد ما فتحش")} message={(overview.error as Error).message} onRetry={() => overview.refetch()} />;
  if (noBranch) return <div className={cn(PAGE, "md:max-w-2xl")}><Head back={HOME} title={t("ابدأ جرد")} /><NoBranch /></div>;
  if (!o) return <Waiting boxes={["h-12", "h-24", "h-72"]} />;
  if (o.open && !busy) return <Navigate to={tenantTo(countUrl(o.open.id))} replace />;

  const parts: Part[] = [
    ...o.groups.filter((g) => g.category_id).map((g) => ({ key: g.category_id!, label: named(g.name ?? "", g.name_en), shelf: shelf(g.shelf_number), left: g.products, body: { scope: "category" as const, category_id: g.category_id! } })),
    // A shelf that is a category's own is offered once.
    ...o.shelves.filter((s) => !o.groups.some((g) => g.category_id && g.shelf_number === s.shelf_number)).map((s) => ({ key: `shelf:${s.shelf_number}`, label: shelf(s.shelf_number), shelf: "", left: s.products, body: { scope: "shelf" as const, shelf: s.shelf_number! } })),
  ];
  const asked = query.get("category") ?? (query.get("shelf") ? `shelf:${query.get("shelf")}` : null);
  const least = smallest(o);
  const usual = parts.find((p) => p.key === asked) ?? parts.find((p) => p.key === (least?.category_id ?? `shelf:${least?.shelf_number}`)) ?? parts[0];
  const scope = choice?.scope ?? (usual ? "part" : "all");
  const part = parts.find((p) => p.key === choice?.part) ?? usual;
  const uncounted = o.products - o.counted, first = !o.counted;
  const n = scope === "all" ? o.products : scope === "uncounted" ? uncounted : part?.left ?? 0;
  const go = () => begin({ warehouse_id: branchId!, show_recorded: show, ...(scope === "part" && part ? part.body : { scope: scope === "uncounted" ? "uncounted" : "all" }) });

  const option = (value: "part" | "uncounted" | "all", label: string, hint: string, side: string) => (
    <label className={cn("flex min-h-16 cursor-pointer items-center gap-3 px-4 py-3 md:px-5", scope === value ? "bg-background" : "hover:bg-background")}>
      <input type="radio" name="scope" className="size-5 shrink-0 accent-primary" checked={scope === value} onChange={() => setChoice({ scope: value })} />
      <span className="min-w-0 flex-1"><b className="block font-semibold">{label}</b><small className="block text-[13px] text-muted-foreground">{hint}</small></span>
      <span className="shrink-0 text-[13px] text-muted-foreground">{side}</span>
    </label>
  );
  const chip = "cursor-pointer rounded-lg border border-input bg-card px-3.5 py-2.5 text-[15px] has-checked:border-primary has-checked:font-semibold has-checked:text-primary has-checked:ring-1 has-checked:ring-primary has-focus-visible:ring-3 md:py-2 md:text-sm";
  return (
    <div className={cn(PAGE, "md:max-w-2xl")}>
      <Head back={HOME} title={t(first ? "أول جرد" : "ابدأ جرد")} />
      {warehouses.length > 1 && (
        <Panel title={t("أنهي فرع؟")}>
          <div className={cn(PAD, "flex flex-wrap gap-2")}>{warehouses.map((w) => (
            <label key={w.id} className={chip}><input type="radio" name="branch" className="sr-only" checked={w.id === branchId} onChange={() => { setBranchId(w.id); setChoice(null); }} />{w.name}</label>
          ))}</div>
        </Panel>
      )}
      <OnTheirWay branch={branchId} />
      <Panel title={t("هتعدّ إيه؟")}>
        {parts.length > 0 && option("part", t("تصنيف أو رف"), t("أسهل بداية: حتة صغيرة تخلص في مرة"), "")}
        {scope === "part" && parts.length > 0 && (
          <div className="flex flex-wrap gap-2 bg-background px-4 pb-4 md:px-5">{parts.map((p) => (
            <label key={p.key} className={chip}><input type="radio" name="part" className="sr-only" checked={p.key === part?.key} onChange={() => setChoice({ scope: "part", part: p.key })} />{p.label} {p.shelf && <small className="text-[13px] font-normal text-muted-foreground">{p.shelf}</small>}</label>
          ))}</div>
        )}
        {uncounted > 0 && !first && <div className="border-t border-line">{option("uncounted", t("اللي لسه ما اتجردش بس"), t("بيسيب اللي اتعدّ قبل كده"), items(uncounted))}</div>}
        <div className={parts.length ? "border-t border-line" : ""}>{option("all", t("كل المحل"), t("ممكن تكمّله على كذا يوم"), items(o.products))}</div>
      </Panel>
      {!first && (
        <Panel><div className={cn(PAD, "flex items-center gap-4")}>
          <label htmlFor="st-show" className="min-w-0 flex-1"><b className="block font-semibold">{t("اللي بيعدّ يشوف رقم السيستم")}</b><small className="block text-[13px] leading-relaxed text-muted-foreground">{t("مقفول أحسن: بيعدّ اللي قدامه، مش اللي مكتوب. انت بتشوف الفرق في المراجعة.")}</small></label>
          <Switch id="st-show" checked={show} onCheckedChange={setShow} aria-label={t("اللي بيعدّ يشوف رقم السيستم")} />
        </div></Panel>
      )}
      <Panel title={t("قبل ما تبدأ")}>
        <ul className={cn(PAD, "grid gap-3 text-[14px] leading-relaxed")}>
          <li className="flex gap-3"><Truck className="mt-1 size-[18px] shrink-0 text-muted-foreground" aria-hidden />{t(first ? "عِدّ كل اللي قدامك. واللي عدّيته ما تسجّلش استلامه بعد كده، عشان ما يتحسبش مرتين." : "بضاعة وصلت ولسه ما اتسجلتش؟ سجّل استلامها الأول.")}</li>
          <li className="flex gap-3"><ShoppingBag className="mt-1 size-[18px] shrink-0 text-muted-foreground" aria-hidden />{t("المتجهّز لطلبات الموقع شيله على جنب وما تعدّهوش: اتخصم خلاص.")}</li>
        </ul>
      </Panel>
      <div className={FOOT}><Button className={cn(TAP, "flex-1 md:ms-auto md:min-w-56 md:flex-none")} disabled={busy || (scope === "part" && !part)} onClick={go}>{t("ابدأ العد")}{n > 0 && <span className="opacity-80">· {items(n)}</span>}</Button></div>
    </div>
  );
}
