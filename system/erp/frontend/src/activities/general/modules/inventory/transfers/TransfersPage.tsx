// Goods between branches: what waits for this person first (a decision, goods to receive, a branch's request),
// then what is on the way, then the past.
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeftRight, CircleAlert, Ellipsis, Plus } from "lucide-react";
import { Button } from "@/components/kit/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/kit/dropdown-menu";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { useTenantNav } from "@app/lib/tenant";
import { useModulesStore } from "@app/stores/modules";
import { Failed, GoTo, Notice, PAD, Panel, ROW, Waiting } from "../stocktake/parts";
import { DECIDE, HOME, type Ask, type Row, MOVE, REQUESTS, SEND, useAsks, useBranches, useOpen, usePast, wanted } from "./api";
import { Asked, Card, Route, Status } from "./parts";
import { useWords } from "./words";

export default function TransfersPage() {
  const { t, tf, items, num, much, named, place, apart, holder, own, when, money } = useWords();
  const can = useAuth((s) => s.can);
  const navigate = useNavigate(), { tenantTo } = useTenantNav();
  const sends = can(SEND), moves = can(MOVE), requests = useModulesStore((s) => s.hasModule("operations")) && sends;
  const branches = useBranches(), open = useOpen(), past = usePast(), asks = useAsks("approved", requests), pending = useAsks("pending", requests), refused = useAsks("cancelled", requests);
  const me = useAuth((s) => s.user?.id);
  const failed = [branches, open, past].find((q) => q.isError && !q.data);
  if (failed) return <Failed title={t("التحويلات ما فتحتش")} message={failed.error!.message} onRetry={() => { void branches.refetch(); void open.refetch(); void past.refetch(); }} />;
  if (!branches.data || !open.data || !past.data) return <Waiting boxes={["h-14", "h-36", "h-56"]} />;

  const place_ = new Map(branches.data.map((b) => [b.id, b]));
  const everywhere = branches.data.every((b) => b.mine);
  const short = open.data.items.filter((r) => r.status === "short"), moving = open.data.items.filter((r) => r.status !== "short");
  // Someone who reaches every branch leaves receiving to whoever works there, and can still do it from the transfer.
  const arriving = moving.filter((r) => r.may.receive && !(everywhere && place_.get(r.to_place.id)?.others_receive));
  const way = moving.filter((r) => !arriving.includes(r));
  const prepare = (asks.data ?? []).filter((a) => place_.get(a.metadata.from_id)?.mine), wanted_ = new Set(prepare.map((a) => a.id));
  const answer = can(DECIDE) ? (pending.data ?? []).filter((a) => place_.get(a.metadata.from_id)?.mine) : [];
  // One's own requests, until the goods are sent; a refused one stays two weeks, to be read.
  const asked = [...(pending.data ?? []), ...(asks.data ?? []), ...(refused.data ?? []).filter((a) => a.metadata.refused && Date.now() - Date.parse(a.metadata.cancelled_at ?? "") < 14 * 864e5)]
    .filter((a) => a.created_by === String(me) && !answer.includes(a) && !wanted_.has(a.id));
  const goods = (a: Ask) => { const lines = wanted(a); return lines.slice(0, 4).map((l) => `${num(l.qty)} × ${apart(l.name)}`).join(t("، ")) + (lines.length > 4 ? ` ${tf("و{items} كمان", { items: items(lines.length - 4) })}` : ""); };
  const gone = past.data.pages.flatMap((p) => p.items);
  const mine = short.some((r) => r.may.decide);
  const gap = (r: Row) => {
    if (!r.gap) return null;
    const n = much(r.gap.qty, r.gap), name = apart(named(r.gap.name, r.gap.name_en));
    const more = r.missing > 1 && tf("و{items} كمان", { items: items(r.missing - 1) });
    return [[tf(r.gap.extra ? "وصل زيادة {n} من {name}" : "ناقص {n} من {name}", { n, name }), more].filter(Boolean).join(" "), !r.gap.extra && tf("على {who}", { who: holder(r) })].filter(Boolean).join(" · ");
  };
  const list = (rows: Row[]) => <ul>{rows.map((r) => <Moved key={r.id} r={r} />)}</ul>;
  const several = (sends ? branches.data : branches.data.filter((b) => b.mine)).length > 1;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:mx-auto md:max-w-6xl">
      <header className={cn("flex items-center justify-between gap-3", !everywhere && requests && several && "max-md:grid")}>
        <div className="min-w-0"><h1 className="text-xl font-bold tracking-tight sm:text-2xl">{t("التحويلات")}</h1><p className="text-[14px] text-muted-foreground">{t("البضاعة اللي بتتنقل بين فروعك.")}</p></div>
        {moves && several && <div className="flex shrink-0 gap-2">
          {requests && !everywhere && <GoTo to={`${HOME}/ask`} className="max-md:flex-1">{t("اطلب بضاعة")}</GoTo>}
          <GoTo primary to={`${HOME}/new`} className="max-md:flex-1"><Plus className="size-5" aria-hidden />{t("تحويل جديد")}</GoTo>
          {/* Who works in every branch mostly moves goods himself; he can still ask a store to prepare them. */}
          {requests && everywhere && <DropdownMenu>
            <DropdownMenuTrigger render={<Button variant="outline" className="size-12 p-0 md:size-10" aria-label={t("أوامر تانية")} />}><Ellipsis className="size-5" aria-hidden /></DropdownMenuTrigger>
            <DropdownMenuContent align="end"><DropdownMenuItem className="min-h-11" onClick={() => navigate(tenantTo(`${HOME}/ask`))}>{t("اطلب بضاعة")}</DropdownMenuItem></DropdownMenuContent>
          </DropdownMenu>}
        </div>}
      </header>
      {short.length > 0 && (
        <Panel tone="ask" title={<><CircleAlert className="size-5" aria-hidden />{t(mine ? "محتاج قرارك" : "مستني قرار الإدارة")}</>}>
          <ul>{short.map((r) => <Card key={r.id} title={<Route from={r.from_place} to={r.to_place} />} text={gap(r)}><GoTo to={`${HOME}/${r.id}`}>{t(r.may.decide ? "شوف وقرّر" : "التفاصيل")}</GoTo></Card>)}</ul>
        </Panel>
      )}
      {answer.length > 0 && (
        <Panel tone="ask" title={<><CircleAlert className="size-5" aria-hidden />{t("محتاج موافقتك")}</>}><ul>{answer.map((a) => (
          <Card key={a.id} title={<b className="font-semibold">{tf("{place} طالب {items}", { place: place({ name: a.metadata.to }), items: items(a.metadata.items?.length ?? 0) })}</b>} text={goods(a)}><GoTo to={`${REQUESTS}/${a.id}`}>{t("شوف الطلب")}</GoTo></Card>
        ))}</ul></Panel>
      )}
      {arriving.length > 0 && (
        <Panel title={t("جاية لك")}><ul>{arriving.map((r) => (
          <Card key={r.id} title={<b className="font-semibold">{tf("من {place}", { place: place(r.from_place) })}</b>} text={[items(r.missing), tf("مع {who}", { who: holder(r) }), when(r.sent_at)].join(" · ")}>
            <GoTo primary to={`${HOME}/${r.id}/receive`}>{t("استلم")}</GoTo>
          </Card>
        ))}</ul></Panel>
      )}
      {prepare.length > 0 && (
        <Panel title={t("طلبات الفروع")}><ul>{prepare.map((a) => (
          <Card key={a.id} title={<b className="font-semibold">{tf("{place} طالب {items}", { place: place({ name: a.metadata.to }), items: items(wanted(a).length) })}</b>} text={goods(a)}><GoTo to={`${HOME}/new?request=${a.id}`}>{t("جهّزها")}</GoTo></Card>
        ))}</ul></Panel>
      )}
      {asked.length > 0 && (
        <Panel title={t("طلباتك")}><ul>{asked.map((a) => (
          <li key={a.id} className={ROW}><Link to={tenantTo(`${REQUESTS}/${a.id}`)} className="flex min-h-16 items-center justify-between gap-3 px-4 py-2.5 hover:bg-background md:px-5">
            <span className="min-w-0 [overflow-wrap:anywhere]"><b className="block font-semibold">{tf("من {place}", { place: place({ name: a.metadata.from }) })}</b><span className="block text-[13px] text-muted-foreground"><bdi dir="ltr" className="whitespace-nowrap tabular-nums">{a.doc_number}</bdi> · {items(a.metadata.items?.length ?? 0)} · {when(a.created_at)}</span></span>
            <Asked of={a.metadata.refused ? "refused" : a.status === "approved" ? "approved" : "pending"} />
          </Link></li>
        ))}</ul></Panel>
      )}
      {way.length > 0 && <Panel title={t("في الطريق")} side={can(DECIDE) && Number(open.data.value) > 0 && tf("بضاعتك اللي لسه ما وصلتش: {value}", { value: money(open.data.value!) })}>{list(way)}</Panel>}
      {gone.length > 0 && (
        <Panel title={own.past}>
          {list(gone)}
          {past.hasNextPage && <div className={cn(PAD, "border-t border-line")}><Button variant="outline" className="h-11 md:h-10" disabled={past.isFetchingNextPage} onClick={() => void past.fetchNextPage()}>{t("هات الأقدم")}</Button></div>}
        </Panel>
      )}
      {!open.data.items.length && !gone.length && !prepare.length && !answer.length && !asked.length && <Notice icon={<ArrowLeftRight className="size-8" aria-hidden />} title={t("لسه مفيش تحويلات")} text={t("لما تنقل بضاعة من مكان لمكان، هتلاقيها هنا.")} />}
    </div>
  );
}

function Moved({ r }: { r: Row }) {
  const { items, when } = useWords();
  const { tenantTo } = useTenantNav();
  return (
    <li className={ROW}>
      <Link to={tenantTo(`${HOME}/${r.id}`)} className="flex min-h-16 items-center justify-between gap-3 px-4 py-2.5 hover:bg-background md:px-5">
        <span className="min-w-0 [overflow-wrap:anywhere]"><Route from={r.from_place} to={r.to_place} /><span className="block text-[13px] text-muted-foreground"><bdi dir="ltr" className="whitespace-nowrap tabular-nums">{r.number}</bdi> · {items(r.products)} · {when(r.sent_at)}</span></span>
        <Status of={r.status} />
      </Link>
    </li>
  );
}
