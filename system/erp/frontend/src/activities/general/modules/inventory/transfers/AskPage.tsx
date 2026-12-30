// Asking another branch for goods. It never shows how much that branch has: who may read it is told whether there is
// enough, and anyone else is told nothing about it.
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeftRight } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Input } from "@/components/kit/input";
import { useToast } from "@/components/ui";
import { useDebounced } from "@/lib/useDebounced";
import { cn } from "@/lib/utils";
import { useBranch } from "@app/components/AppShell";
import { newLocalId } from "@app/lib/offline";
import { useTenantNav } from "@app/lib/tenant";
import { Failed, FOOT, Head, Notice, PAD, PAGE, Panel, TAP, Waiting } from "../stocktake/parts";
import { askFor, type Branch, HOME, type Request, useBranches, useEnough, useRequest } from "./api";
import { amount, Goods, useGoods } from "./Goods";
import { FIELD, PICK, Pick, useOnce } from "./parts";
import { useWords } from "./words";

/** `again`: a refused request's goods, to ask for once more. */
export default function AskPage() {
  const { t } = useWords();
  const [query] = useSearchParams();
  const again = query.get("again");
  const branches = useBranches(), before = useRequest(again);
  const failed = [branches, before].find((q) => q.isError && !q.data);
  if (failed) return <Failed title={t("الطلب ما فتحش")} message={failed.error!.message} onRetry={() => { void branches.refetch(); if (again) void before.refetch(); }} />;
  if (!branches.data || (again && !before.data)) return <Waiting boxes={["h-12", "h-24", "h-64"]} />;
  if (branches.data.length < 2 || !branches.data.some((b) => b.mine)) return <><Head back={HOME} title={t("اطلب بضاعة")} /><Notice icon={<ArrowLeftRight className="size-8" aria-hidden />} title={t("اطلب بضاعة")} text={t("التحويل بيبقى بين مكانين. ضيف فرع أو مخزن تاني الأول.")} /></>;
  return <Form key={again} branches={branches.data} before={before.data} />;
}

function Form({ branches, before }: { branches: Branch[]; before?: Request }) {
  const { t, lang } = useWords();
  const { tenantTo } = useTenantNav();
  const navigate = useNavigate(), qc = useQueryClient();
  const { toast } = useToast();
  const { branchId } = useBranch();
  const mine = branches.filter((b) => b.mine);
  const [to, setTo] = useState(() => (mine.find((b) => b.id === before?.to_place.id) ?? mine.find((b) => b.id === branchId) ?? mine[0]).id);
  const [from, setFrom] = useState(() => (branches.find((b) => b.id === before?.from_place.id && b.id !== to) ?? branches.find((b) => b.id !== to))!.id);
  const [note, setNote] = useState("");
  const [client] = useState(newLocalId);
  const goods = useGoods((before?.lines ?? []).map((l) => ({ product: { ...l, id: l.product_id }, qty: String(Number(l.asked)) })));
  const lines = goods.items.flatMap((i) => { const n = amount(i); return n?.gt(0) ? [{ product_id: i.product.id, qty: n.toString() }] : []; });
  const enough = useEnough(from, JSON.parse(useDebounced(JSON.stringify(lines), 400)) as typeof lines);
  const send = useMutation({
    mutationFn: () => askFor({ from_warehouse_id: from, to_warehouse_id: to, items: lines, notes: note.trim() || null, client_id: client }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["operations"] }); toast("success", t("الطلب اتبعت. هيوصلك الرد هنا.")); navigate(tenantTo(HOME)); },
    onError: (e: Error) => toast("error", e.message),
  });
  const go = useOnce(send);
  const flip = (id: string) => { setTo(id); if (id === from) setFrom(branches.find((b) => b.id !== id)!.id); };
  const pick = (value: string, list: Branch[], set: (id: string) => void) => (list.length === 1 ? <span className={cn(PICK, "flex items-center bg-muted font-normal")}>{list[0].name}</span>
    : <Pick value={value} onChange={(e) => set(e.target.value)}>{list.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Pick>);
  return (
    <div className={cn(PAGE, "md:max-w-2xl")}>
      <Head back={HOME} title={t("اطلب بضاعة")} />
      <Panel><div className={cn(PAD, "grid gap-3 md:grid-cols-2")}>
        <label className="grid gap-1.5 text-sm font-medium"><span>{t("هتطلب من")}</span>{pick(from, branches.filter((b) => b.id !== to), setFrom)}</label>
        <label className="grid gap-1.5 text-sm font-medium"><span>{t("توصل لـ")}</span>{pick(to, mine, flip)}</label>
      </div></Panel>
      <Goods of={goods} title={t("محتاج إيه؟")} under={(i) => {
        const said = amount(i)?.gt(0) ? enough.data?.find((e) => e.product_id === i.product.id) : undefined;
        return said && <p className={cn("text-[13px]", said.enough ? "text-success-ink" : "text-warning-ink")}>{t(said.enough ? "فيه كفاية هناك" : "الموجود هناك أقل من كده")}</p>;
      }} />
      <Panel><div className={PAD}><label className="grid gap-1.5 text-sm font-medium"><span>{t("ملاحظة")}</span><Input className={FIELD} autoComplete="off" maxLength={1000} value={note} lang={lang(note)} onChange={(e) => setNote(e.target.value)} /></label></div></Panel>
      <div className={cn(FOOT, "md:justify-end")}><Button className={cn(TAP, "flex-1 md:min-w-44 md:flex-none")} disabled={!goods.ready() || send.isPending} onClick={() => go()}>{t("ابعت الطلب")}</Button></div>
    </div>
  );
}
