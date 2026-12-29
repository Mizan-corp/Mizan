// Sending goods to another branch: from where, to where, what, and who takes them. What a line can't send is said
// on the line, with the way out of it. For who works in both ends and has nobody there, one tap moves the goods.
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeftRight } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Input } from "@/components/kit/input";
import { useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { D, latinDigits } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { useBranch } from "@app/components/AppShell";
import { TwoReadings } from "@app/components/TwoReadings";
import { newLocalId } from "@app/lib/offline";
import { readQuantity, readsTwoWays } from "@app/lib/quantity";
import { useTenantNav } from "@app/lib/tenant";
import { saveCount } from "../api";
import { Box, Failed, FOOT, GoTo, Head, Notice, PAD, PAGE, Panel, TAP, Waiting } from "../stocktake/parts";
import { type Ask, type Branch, fulfil, HOME, SEND, send, TOUCHED, useAsks, useBranches, useStock, useTransfer, wanted } from "./api";
import { amount, Goods, type Item, type Product, useGoods } from "./Goods";
import { Alert, FIELD, PICK, Pick, QUIET } from "./parts";
import { useWords } from "./words";

interface Start { from: string; to: string; items: Item[]; ask: Ask | null }

/** The form as it opens: empty, what a branch asked for (`request`), a transfer's goods on their way back (`back`), or a
 * product a branch ran out of (`product`, `to`). */
export default function SendPage() {
  const words = useWords(), { t } = words;
  const [query] = useSearchParams();
  const request = query.get("request"), back = query.get("back"), one = query.get("product");
  const branches = useBranches(), asks = useAsks("approved", !!request), returned = useTransfer(back);
  const { branchId } = useBranch(), can = useAuth((s) => s.can);
  const ask = asks.data?.find((a) => a.id === request) ?? null;
  const asked = useQuery({
    queryKey: ["products", "asked", request ?? one], enabled: !!ask || !!one,
    queryFn: () => api.get<{ items: Product[] }>(`/products?${(ask ? wanted(ask).map((i) => i.product_id).slice(0, 100) : [one!]).map((id) => `ids=${encodeURIComponent(id)}`).join("&")}`, { page_size: 100 }).then((r) => r.items),
  });
  const failed = [branches, ...(request ? [asks] : []), ...(ask || one ? [asked] : []), ...(back ? [returned] : [])].find((q) => q.isError);
  if (failed) return <Failed title={t("التحويل ما فتحش")} message={failed.error!.message} onRetry={() => { void branches.refetch(); void asks.refetch(); if (back) void returned.refetch(); }} />;
  if (!branches.data || (request && (!asks.data || (ask && !asked.data))) || (one && !asked.data) || (back && !returned.data)) return <Waiting boxes={["h-12", "h-24", "h-64"]} />;

  // Sent or cancelled meanwhile: what is on the page must not leave as an ordinary transfer.
  if (request && !ask) return <><Head back={HOME} title={t("تحويل جديد")} /><Notice icon={<ArrowLeftRight className="size-8" aria-hidden />} title={t("الطلب ده مبقاش مستني تجهيز.")} text={t("ممكن يكون اتبعت أو اتلغى.")}><GoTo to={HOME}>{t("ارجع للتحويلات")}</GoTo></Notice></>;
  const mine = branches.data.filter((b) => b.mine);
  const source = ask && branches.data.find((b) => b.id === ask.metadata.from_id);
  if (source && !source.mine) return <><Head back={HOME} title={t("تحويل جديد")} /><Notice icon={<ArrowLeftRight className="size-8" aria-hidden />} title={ask.doc_number} text={words.tf("الطلب ده بيجهّزه اللي شغال في {place}.", { place: words.place(source) })} /></>;
  const reach = can(SEND) ? branches.data : mine; // the stock permission alone moves goods between one's own branches
  if (reach.length < 2 || !mine.length) return <><Head back={HOME} title={t("تحويل جديد")} /><Notice icon={<ArrowLeftRight className="size-8" aria-hidden />} title={t("تحويل جديد")} text={t(branches.data.length < 2 ? "التحويل بيبقى بين مكانين. ضيف فرع أو مخزن تاني الأول." : "انت مضاف على مكان واحد بس. اطلب من المدير يضيفك على المكان التاني.")} /></>;
  const wants = ask?.metadata.to_id ?? returned.data?.from_place.id ?? query.get("to");
  const from = ([ask?.metadata.from_id, returned.data?.to_place.id, branchId].map((id) => mine.find((b) => b.id === id && id !== wants)).find(Boolean) ?? mine.find((b) => b.id !== wants) ?? mine[0]).id;
  const to = [wants].find((id) => id && id !== from && reach.some((b) => b.id === id)) ?? reach.find((b) => b.id !== from)!.id;
  const unit = new Map((asked.data ?? []).map((p) => [p.id, p]));
  const items: Item[] = ask ? wanted(ask).map((i) => ({ product: unit.get(i.product_id) ?? { id: i.product_id, name: i.name, name_en: null, unit: "" }, qty: String(i.qty) }))
    : one ? (asked.data ?? []).map((product) => ({ product, qty: "" })) : Object.values((returned.data?.lines ?? []).reduce<Record<string, Item>>((all, l) => {
      if (Number(l.arrived)) all[l.product_id] = { product: { id: l.product_id, name: l.name, name_en: l.name_en, unit: l.unit }, qty: D(all[l.product_id]?.qty ?? 0).plus(l.arrived).toString() };
      return all;
    }, {}));
  return <Form key={`${request}|${back}|${one}`} branches={reach} start={{ from, to, items, ask }} />;
}

function Form({ branches, start }: { branches: Branch[]; start: Start }) {
  const { t, tf, place, apart, much } = useWords();
  const { tenantTo } = useTenantNav();
  const navigate = useNavigate(), qc = useQueryClient();
  const { toast } = useToast();
  const can = useAuth((s) => s.can), me = useAuth((s) => s.user?.full_name ?? "");
  const [from, setFrom] = useState(start.from), [to, setTo] = useState(start.to);
  const [carrier, setCarrier] = useState("");
  const [counting, setCounting] = useState<Product | null>(null);
  const [client] = useState(newLocalId);
  const goods = useGoods(start.items, !!counting), { items, hits } = goods;
  const ids = useMemo(() => [...new Set([...items.map((i) => i.product.id), ...hits.map((p) => p.id)])], [items, hits]);
  const stock = useStock(from, ids);
  const of = (id: string) => (stock.data?.branch === from ? stock.data.of.get(id) : undefined);

  const source = branches.find((b) => b.id === from)!, target = branches.find((b) => b.id === to)!;
  // A request is between two places it names.
  const sources = start.ask ? [source] : branches.filter((b) => b.mine), targets = start.ask ? [target] : branches.filter((b) => b.id !== from);
  const fixed = (b: Branch) => <span className={cn(PICK, "flex items-center bg-muted font-normal")}>{b.name}</span>;
  const over = (i: Item) => { const s = of(i.product.id), n = amount(i); return !!s && (n ? n.gt(s.free) : !s.counted); };
  const ready = goods.ready && items.every((i) => of(i.product.id) && !over(i));

  const run = useMutation({
    mutationFn: (arrived: boolean) => {
      const body = { from_warehouse_id: from, to_warehouse_id: to, carrier: carrier.trim() || null, arrived, client_id: client, items: items.map((i) => ({ product_id: i.product.id, qty: amount(i)!.toString() })) };
      return start.ask ? fulfil(start.ask.id, body) : send(body);
    },
    onSuccess: (_, arrived) => {
      for (const k of TOUCHED) void qc.invalidateQueries({ queryKey: [k] });
      toast("success", tf(arrived ? "اتنقلت لـ{place}." : "اتبعتت. {place} هيستلمها.", { place: place(target) }));
      navigate(tenantTo(HOME));
    },
    onError: (e: Error) => { toast("error", e.message); void stock.refetch(); if (start.ask) void qc.invalidateQueries({ queryKey: ["operations"] }); },
  });

  const have = (p: Product) => { const s = of(p.id); return s ? (s.counted ? tf("المتاح {n}", { n: much(s.free, p) }) : t("لسه ما اتجردش هنا")) : "…"; };
  const button = (label: string, arrived: boolean, look: "main" | "outline" | "quiet") => (
    <Button variant={look === "main" ? "default" : "outline"} disabled={!ready || run.isPending} onClick={() => run.mutate(arrived)}
      className={cn(look === "quiet" ? cn(QUIET, "border-transparent bg-transparent") : TAP, "flex-1 md:flex-none", look === "main" && "md:min-w-44")}>{t(label)}</Button>
  );
  const flip = (id: string) => { setFrom(id); if (id === to) setTo(branches.find((b) => b.id !== id)!.id); };
  return (
    <div className={cn(PAGE, "md:max-w-2xl")}>
      <Head back={HOME} title={t("تحويل جديد")} sub={start.ask && <bdi dir="ltr">{start.ask.doc_number}</bdi>} />
      <Panel><div className={cn(PAD, "grid gap-3 md:grid-cols-2")}>
        <label className="grid gap-1.5 text-sm font-medium"><span>{t("من")}</span>
          {sources.length === 1 ? fixed(source)
            : <Pick value={from} onChange={(e) => flip(e.target.value)}>{sources.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Pick>}</label>
        <label className="grid gap-1.5 text-sm font-medium"><span>{t("إلى")}</span>
          {targets.length === 1 ? fixed(target)
            : <Pick value={to} onChange={(e) => setTo(e.target.value)}>{targets.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Pick>}</label>
      </div></Panel>
      {!target.mine && !target.others_receive && <Alert>{t("محدش في الفرع ده يقدر يأكد الاستلام. اللي بيدير الفرعين يقدر.")}</Alert>}
      <Goods of={goods} title={t("البضاعة")} have={have} bad={over} under={(i, set) => {
        const s = of(i.product.id);
        return s && over(i) && (
          <p className="mt-1 text-[14px] text-destructive-ink">
            {!s.counted ? <>{t("لازم نعرف فيه كام هنا قبل ما يتنقل.")} {can("inventory|inventory:approve_count") && <button type="button" className="min-h-8 underline underline-offset-4" onClick={() => setCounting(i.product)}>{t("اكتب فيه كام")}</button>}</>
              : <>{tf("المتاح {n} بس.", { n: much(s.free, i.product) })} {Number(s.free) > 0 && <button type="button" className="min-h-8 underline underline-offset-4" onClick={() => set(D(s.free).toString())}>{tf("خليها {n}", { n: much(s.free, i.product) })}</button>}</>}
          </p>
        );
      }} />
      {(target.others_receive || !target.mine) && (
        <Panel><div className={PAD}>
          <label className="grid gap-1.5 text-sm font-medium"><span>{t("مين هياخدها؟")}</span><Input className={FIELD} autoComplete="off" maxLength={120} value={carrier} onChange={(e) => setCarrier(e.target.value)} placeholder={t("اسم السواق أو الموظف")} /></label>
          <p className="mt-2 text-[14px] leading-relaxed text-muted-foreground">{tf("لو نقصت حاجة، هيبان إنها كانت معاه. لو سيبتها فاضية هتبقى على {who}.", { who: apart(me) })}</p>
        </div></Panel>
      )}
      <div className={cn(FOOT, "md:justify-end")}>
        {!target.mine ? button("ابعتها", false, "main")
          : target.others_receive ? <>{button("ابعتها", false, "main")}{button("وصلت خلاص", true, "outline")}</>
            : <>{button("انقلها دلوقتي", true, "main")}{button("هتوصل بعدين", false, "quiet")}</>}
      </div>
      {counting && <HowMany product={counting} place={source} onClose={() => setCounting(null)} onSaved={() => { setCounting(null); for (const k of TOUCHED) void qc.invalidateQueries({ queryKey: [k] }); }} />}
    </div>
  );
}

/** The branch's first count of a product, asked for before any of it leaves. */
function HowMany({ product, place: at, onClose, onSaved }: { product: Product; place: Branch; onClose: () => void; onSaved: () => void }) {
  const { t, tf, name, place } = useWords();
  const { toast } = useToast();
  const [qty, setQty] = useState("");
  const n = readQuantity(qty, product.unit);
  const save = useMutation({
    mutationFn: () => saveCount({ warehouse_id: at.id, note: null, items: [{ product_id: product.id, qty: n!.toString() }] }),
    onSuccess: (r) => { if (r.items[0]?.status === "needs_approval") toast("error", t("العدد ده محتاج موافقة المدير.")); onSaved(); },
    onError: (e: Error) => toast("error", e.message),
  });
  const ok = n !== null && n.gte(0) && !save.isPending;
  return (
    <Box title={name(product)} onClose={onClose} foot={<Button className={cn(TAP, "flex-1")} disabled={!ok} onClick={() => save.mutate()}>{t("سجّل")}</Button>}>
      <label className="grid gap-1.5 font-medium"><span>{tf("فيه كام دلوقتي في {place}؟", { place: place(at) })}</span>
        <Input className={FIELD} dir="ltr" inputMode="decimal" autoComplete="off" value={qty} onChange={(e) => setQty(latinDigits(e.target.value))} onKeyDown={(e) => { if (e.key === "Enter" && ok) save.mutate(); }} /></label>
      {readsTwoWays(qty, product.unit) && <TwoReadings typed={qty} unit={product.unit} onPick={setQty} className="mt-2" />}
      <p className="mt-2 text-[14px] text-muted-foreground">{t("عِدّه قبل ما تطلّع منه.")}</p>
    </Box>
  );
}
