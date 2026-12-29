// The first page: the count under way, what still lacks a price or a cost, past counts, and how much of
// the shop is counted. A shop with nothing counted sees «أول جرد» and its smallest shelf instead.
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ClipboardCheck, Plus, ScanBarcode } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Select, useToast } from "@/components/ui";
import { dayMonth, dateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { useBranch } from "@app/components/AppShell";
import { REMEMBERED, remembered } from "@app/lib/connection";
import { useTenantNav } from "@app/lib/tenant";
import { InventoryHeader } from "../components/InventoryHeader";
import { NoBranch } from "../components/NoBranch";
import { APPROVE, BOOKS, COUNT, type Group, KEYS, type Overview, type Scope, start, type Stocktake, useOverview, usePast } from "./api";
import { HeldHere } from "./HeldHere";
import { Failed, GoTo, Meter, Notice, PAD, Panel, ROW, SignedMoney, SMALL, TAP, Waiting } from "./parts";
import { useSender } from "./useCounting";
import { num, useWords } from "./words";

export const HOME = "/inventory/stocktakes";
export const countUrl = (id: string) => `${HOME}/${id}/count`;
export const startUrl = (g: { category_id?: string | null; shelf_number: string | null }) =>
  `${HOME}/start?${g.category_id ? `category=${g.category_id}` : `shelf=${encodeURIComponent(g.shelf_number ?? "")}`}`;

/** Starts a count and opens it. */
export function useStart() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const { tenantTo } = useTenantNav();
  const { toast } = useToast();
  const [busy, setBusy] = useState(false);
  const begin = async (body: { warehouse_id: string; scope: Scope; category_id?: string; shelf?: string; show_recorded: boolean }) => {
    setBusy(true);
    try {
      const { id } = await start(body);
      void client.invalidateQueries({ queryKey: KEYS.all });
      navigate(tenantTo(countUrl(id)));
    } catch (e) {
      toast("error", (e as Error).message);
      setBusy(false);
    }
  };
  return { busy, begin };
}

/** When a part was last counted. Stock entered by hand or received is known without ever being counted. */
const lastCount = (g: Group, t: (s: string) => string, tf: (s: string, v: Record<string, string>) => string): string =>
  g.last_counted_at ? tf("آخر جرد {day}", { day: dayMonth(g.last_counted_at) }) : t(g.counted ? "رصيده متسجل من غير جرد" : "لسه ما اتجردش");

/** The smallest part still to count: a category, or a shelf in a shop that files by shelf. */
export function smallest(o: Overview): (Pick<Group, "shelf_number" | "products" | "counted"> & Partial<Group>) | undefined {
  const parts = [...o.groups.filter((g) => g.category_id), ...(o.groups.some((g) => g.category_id) ? [] : o.shelves)];
  return parts.filter((g) => g.counted < g.products).sort((a, b) => a.products - a.counted - (b.products - b.counted))[0];
}

export default function StocktakesPage() {
  const { t, tf } = useWords();
  const { branchId, noBranch } = useBranch();
  const can = useAuth((s) => s.can);
  const owner = can(APPROVE), books = !owner && can(BOOKS), counts = owner || can(COUNT);
  const overview = useOverview(counts ? branchId : null);
  const past = usePast(branchId, owner);
  useSender(); // counts left on this device from last time go out from here too
  const o = overview.data;
  const first = !!o && !o.counted && !o.open;
  if (!counts) return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <InventoryHeader title={t("الجرد")} subtitle={t("الجرد اللي اتعتمد في كل فرع، وغيّر إيه.")} />
      <Books />
    </div>
  );
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <InventoryHeader tabs="desk" title={t("الجرد")} subtitle={t("عِدّ المحل حتة حتة. البيع شغال عادي وانت بتعدّ.")}
        actions={o && !first && !o.open && owner ? <GoTo primary to={`${HOME}/start`}><Plus className="size-4" aria-hidden />{t("ابدأ جرد")}</GoTo> : undefined} />
      <HeldHere />
      {overview.isError && !o ? <Failed title={t("الجرد ما فتحش")} message={(overview.error as Error).message} onRetry={() => overview.refetch()} />
        : !o ? (noBranch ? <NoBranch /> : <div className="grid gap-4 lg:grid-cols-2"><Waiting boxes={["h-44", "h-52"]} /><Waiting boxes={["h-96"]} /></div>)
          : !owner && !o.open ? <Notice icon={<ClipboardCheck className="size-8" aria-hidden />} title={t("الجرد")} text={t("لسه مفيش جرد مفتوح. صاحب المحل هو اللي بيبدأه، وبعدها هتلاقيه هنا.")} />
            : first ? <First o={o} branch={branchId!} />
              : (
                <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] lg:gap-5">
                  <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
                    {o.open && <Under open={o.open} owner={owner} first={!o.counted} />}
                    {owner && o.unfinished > 0 && <FinishThese n={o.unfinished} />}
                    {owner && !!past.data?.some((s) => s.status !== "open") && <Panel title={t("اللي فات")}><ul>{past.data.filter((s) => s.status !== "open").map((s) => <Past key={s.id} s={s} />)}</ul></Panel>}
                  </div>
                  {o.counted > 0 && (
                    <Panel title={t("المحل كله")} side={tf("معروف رصيد {n} من {of} صنف", { n: num(o.counted), of: num(o.products) })}>
                      <div className={cn(PAD, "border-b border-line")}><Meter n={o.counted} of={o.products} /></div>
                      <ul>{o.groups.map((g) => <Part key={g.category_id ?? "none"} g={g} live={o.open?.scope === "category" && o.open.category_id === g.category_id} may={owner && !o.open} />)}</ul>
                    </Panel>
                  )}
                </div>
              )}
      {books && <Books />}
    </div>
  );
}

/** The closed counts of every branch an accountant reads, whether or not he works in one: to read and print. */
function Books() {
  const { t } = useWords();
  const { branchId } = useBranch();
  const [chosen, setChosen] = useState<string | null>(null);
  const branches = useQuery({ queryKey: ["warehouses"], queryFn: () => remembered<{ id: string; name: string; seen?: boolean }[]>("/stock/warehouses"), staleTime: 5 * 60_000, ...REMEMBERED });
  const all = branches.data?.filter((b) => b.seen !== false) ?? [];
  const at = chosen ?? branchId ?? all[0]?.id ?? null;
  const past = usePast(at, true);
  const closed = past.data?.filter((s) => s.status !== "open");
  if (branches.data && !all.length) return <NoBranch />;
  return <>
    {all.length > 1 && <Select aria-label={t("الفرع")} className="h-11 w-full sm:w-72" value={at ?? ""} onChange={(e) => setChosen(e.target.value)}>{all.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select>}
    {past.isError && !closed ? <Failed title={t("الجرد ما فتحش")} message={(past.error as Error).message} onRetry={() => past.refetch()} />
      : !closed ? <Waiting boxes={["h-52"]} />
        : closed.length ? <Panel title={t("اللي فات")}><ul>{closed.map((s) => <Past key={s.id} s={s} />)}</ul></Panel>
          : <Notice icon={<ClipboardCheck className="size-8" aria-hidden />} title={t("مفيش جرد اتعتمد")} text={t("أول ما جرد يتعتمد في الفرع ده هتلاقيه هنا.")} />}
  </>;
}

function First({ o, branch }: { o: Overview; branch: string }) {
  const { t, items, named, shelf } = useWords();
  const { busy, begin } = useStart();
  const least = smallest(o);
  const icon = <ClipboardCheck className="size-9" aria-hidden />;
  if (!o.products) return (
    <Notice icon={icon} title={t("أول جرد")} text={t("مش لازم أصنافك تكون متسجلة. امسح الباركود أو اكتب الاسم، وكل صنف بيتضاف وانت بتعدّ. السعر والتكلفة بعدين.")}>
      <Button className={TAP} disabled={busy} onClick={() => begin({ warehouse_id: branch, scope: "all", show_recorded: false })}><ScanBarcode className="size-5" aria-hidden />{t("ابدأ العد")}</Button>
      <GoTo to="/products">{t("عندي ملف إكسل")}</GoTo>
    </Notice>
  );
  const place = shelf(least?.shelf_number);
  const label = least?.category_id ? named(least.name ?? "", least.name_en) : place;
  return (
    <Notice icon={icon} title={t("أول جرد")} text={<>
      <p>{t("عِدّ رف واحد النهارده والباقي على مهلك. البيع شغال عادي، واللي لسه ما اتعدّش بيتباع عادي.")}</p>
      {least && <p className="mt-3 text-foreground">{t("ابدأ بأصغر رف")}: <b className="font-semibold">{label}</b>{least.category_id && place && ` · ${place}`} · {items(least.products)}</p>}
    </>}>
      {least ? <>
        <Button className={TAP} disabled={busy} onClick={() => begin({ warehouse_id: branch, show_recorded: false, ...(least.category_id ? { scope: "category", category_id: least.category_id } : { scope: "shelf", shelf: least.shelf_number! }) })}>
          <ScanBarcode className="size-5" aria-hidden />{t("ابدأ بالرف ده")}</Button>
        <GoTo to={`${HOME}/start`}>{t("اختار غيره")}</GoTo>
      </> : <Button className={TAP} disabled={busy} onClick={() => begin({ warehouse_id: branch, scope: "all", show_recorded: false })}><ScanBarcode className="size-5" aria-hidden />{t("ابدأ العد")}</Button>}
    </Notice>
  );
}

function Under({ open, owner, first }: { open: NonNullable<Overview["open"]>; owner: boolean; first: boolean }) {
  const { t, tf, items, names, title } = useWords();
  const known = open.planned > open.products || open.scope !== "all";
  return (
    <Panel title={open.planned ? title(open) : t("أول جرد")}>
      <div className={cn(PAD, "grid gap-3")}>
        <p className="text-xl font-semibold">{known ? tf("اتعدّ {n} من {of}", { n: num(open.products), of: num(open.planned) }) : open.products ? tf("اتعدّ {items}", { items: items(open.products) }) : t("لسه محدش عدّ حاجة")}</p>
        {known && <Meter n={open.products} of={open.planned} />}
        <p className="text-[14px] text-muted-foreground">{tf("بدأ {when}، {branch}", { when: dateTime(open.started_at), branch: open.warehouse_name })}{open.counted_by.length > 0 && <>. {tf("عدّ: {who}", { who: names(open.counted_by) })}</>}</p>
        <div className="flex flex-wrap gap-2">
          <GoTo primary to={countUrl(open.id)} className="flex-1 sm:flex-none"><ScanBarcode className="size-5" aria-hidden />{t("كمّل العد")}</GoTo>
          {owner && <GoTo to={`${HOME}/${open.id}`} className="flex-1 sm:flex-none">{t(first ? "راجع اللي اتعدّ" : "راجع الفرق")}</GoTo>}
        </div>
      </div>
    </Panel>
  );
}

export function FinishThese({ n, primary }: { n: number; primary?: boolean }) {
  const { t, items } = useWords();
  return (
    <Panel title={t("كمّل دول")} side={items(n)}>
      <div className={cn(PAD, "grid justify-items-start gap-3 text-[15px] md:text-sm")}><p>{t("ناقص سعر أو تكلفة.")}</p><GoTo primary={primary} to={`${HOME}/unfinished`}>{t("كمّلهم")}</GoTo></div>
    </Panel>
  );
}

function Past({ s }: { s: Stocktake }) {
  const decides = useAuth((x) => x.can)(APPROVE);
  const { t, tf, items, names, title, en } = useWords();
  const { tenantTo } = useTenantNav();
  const Go = en ? ChevronRight : ChevronLeft;
  const n = Number(s.net ?? 0);
  return (
    <li className={ROW}>
      <Link to={tenantTo(`${HOME}/${s.id}`)} className="flex min-h-16 items-center gap-3 px-4 py-2.5 hover:bg-background md:px-5">
        <span className="min-w-0 flex-1"><b className="block font-semibold [overflow-wrap:anywhere]">{title(s)}</b>
          <span className="block text-[13px] text-muted-foreground">{[dayMonth(s.closed_at ?? s.started_at), items(s.products), s.counted_by.length > 0 && tf("عدّ: {who}", { who: names(s.counted_by) }), s.late > 0 && tf(decides ? "وصل متأخر ومستنيك: {items}" : "وصل متأخر: {items}", { items: items(s.late) })].filter(Boolean).join(" · ")}</span></span>
        <span className="shrink-0 text-end text-sm">
          {s.status === "cancelled" ? <span className="text-muted-foreground">{t("اتلغى")}</span> : s.net === null ? <b className="font-semibold">{t("أول جرد")}</b>
            : <><b className={cn("font-semibold", n < 0 ? "text-destructive-ink" : n > 0 && "text-success-ink")}><SignedMoney value={s.net} /></b><small className="block text-[13px] text-muted-foreground">{t("فرق")}</small></>}
        </span>
        <Go className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      </Link>
    </li>
  );
}

function Part({ g, live, may }: { g: Group; live: boolean; may: boolean }) {
  const { t, tf, named } = useWords();
  return (
    <li className={cn(ROW, "grid min-h-16 grid-cols-[minmax(0,1fr)_88px_76px] items-center gap-3 px-4 py-2.5 md:grid-cols-[minmax(0,1fr)_140px_84px] md:px-5")}>
      <span className="min-w-0"><b className="block font-semibold leading-snug [overflow-wrap:anywhere]">{g.category_id ? named(g.name ?? "", g.name_en) : t("من غير تصنيف")}</b>
        <span className="block text-[13px] text-muted-foreground">{lastCount(g, t, tf)}</span></span>
      <span className="grid gap-1.5 text-[13px]"><span>{tf("{n} من {of}", { n: num(g.counted), of: num(g.products) })}</span><Meter n={g.counted} of={g.products} /></span>
      {live ? <span className="justify-self-end rounded-md bg-chip px-2 py-1 text-xs font-medium text-chip-foreground">{t("بيتعدّ")}</span>
        : may && g.category_id ? <GoTo to={startUrl(g)} className={cn(SMALL, "justify-self-end")}>{t(g.counted && g.counted < g.products ? "كمّل" : "اجرد")}</GoTo> : <span />}
    </li>
  );
}
