// Goods between branches: what waits for this person first (a decision, goods to receive, a branch's request),
// then what is on the way, then the past.
import { Link } from "react-router-dom";
import { CircleAlert, Plus, Truck } from "lucide-react";
import { Button } from "@/components/kit/button";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { useTenantNav } from "@app/lib/tenant";
import { Failed, GoTo, Notice, PAD, Panel, ROW, Waiting } from "../stocktake/parts";
import { DECIDE, HOME, type Row, SEND, useAsks, useBranches, useOpen, usePast } from "./api";
import { Card, Route, Status } from "./parts";
import { useWords } from "./words";

export default function TransfersPage() {
  const { t, tf, items, num, much, named, place, apart, holder, own, when, money } = useWords();
  const can = useAuth((s) => s.can);
  const sends = can(SEND);
  const branches = useBranches(), open = useOpen(), past = usePast(), asks = useAsks(sends);
  const failed = [branches, open, past].find((q) => q.isError && !q.data);
  if (failed) return <Failed title={t("التحويلات ما فتحتش")} message={(failed.error as Error).message} onRetry={() => { void branches.refetch(); void open.refetch(); void past.refetch(); }} />;
  if (!branches.data || !open.data || !past.data) return <Waiting boxes={["h-14", "h-36", "h-56"]} />;

  const place_ = new Map(branches.data.map((b) => [b.id, b]));
  const everywhere = branches.data.every((b) => b.mine);
  const short = open.data.items.filter((r) => r.status === "short"), moving = open.data.items.filter((r) => r.status !== "short");
  // Someone who reaches every branch leaves receiving to whoever works there, and can still do it from the transfer.
  const arriving = moving.filter((r) => r.may.receive && !(everywhere && place_.get(r.to_place.id)?.others_receive));
  const way = moving.filter((r) => !arriving.includes(r));
  const wanted = (asks.data ?? []).filter((a) => place_.get(a.metadata.from_id)?.mine);
  const gone = past.data.pages.flatMap((p) => p.items);
  const mine = short.some((r) => r.may.decide);
  const gap = (r: Row) => {
    if (!r.gap) return null;
    const n = much(r.gap.qty, r.gap), name = apart(named(r.gap.name, r.gap.name_en));
    const more = r.missing > 1 && tf("و{items} كمان", { items: items(r.missing - 1) });
    return [[tf(r.gap.extra ? "وصل زيادة {n} من {name}" : "ناقص {n} من {name}", { n, name }), more].filter(Boolean).join(" "), !r.gap.extra && tf("على {who}", { who: holder(r) })].filter(Boolean).join(" · ");
  };
  const list = (rows: Row[]) => <ul>{rows.map((r) => <Moved key={r.id} r={r} />)}</ul>;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:mx-auto md:max-w-6xl">
      <header className="flex items-center justify-between gap-3">
        <div className="min-w-0"><h1 className="text-xl font-bold tracking-tight sm:text-2xl">{t("التحويلات")}</h1><p className="text-[14px] text-muted-foreground">{t("البضاعة اللي بتتنقل بين فروعك.")}</p></div>
        {sends && branches.data.length > 1 && <GoTo primary to={`${HOME}/new`} className="shrink-0"><Plus className="size-5" aria-hidden />{t("تحويل جديد")}</GoTo>}
      </header>
      {short.length > 0 && (
        <Panel tone="ask" title={<><CircleAlert className="size-5" aria-hidden />{t(mine ? "محتاج قرارك" : "مستني قرار الإدارة")}</>}>
          <ul>{short.map((r) => <Card key={r.id} title={<Route from={r.from_place} to={r.to_place} />} text={gap(r)}><GoTo to={`${HOME}/${r.id}`}>{t(r.may.decide ? "شوف وقرّر" : "التفاصيل")}</GoTo></Card>)}</ul>
        </Panel>
      )}
      {arriving.length > 0 && (
        <Panel title={t("جاية لك")}><ul>{arriving.map((r) => (
          <Card key={r.id} title={<b className="font-semibold">{tf("من {place}", { place: place(r.from_place) })}</b>} text={[items(r.missing), tf("مع {who}", { who: holder(r) }), when(r.sent_at)].join(" · ")}>
            <GoTo primary to={`${HOME}/${r.id}/receive`}>{t("استلم")}</GoTo>
          </Card>
        ))}</ul></Panel>
      )}
      {wanted.length > 0 && (
        <Panel title={t("طلبات الفروع")}><ul>{wanted.map((a) => {
          const lines = a.metadata.items ?? [];
          return (
            <Card key={a.id} title={<b className="font-semibold">{tf("{place} طالب {items}", { place: place({ name: a.metadata.to }), items: items(lines.length) })}</b>}
              text={lines.slice(0, 4).map((l) => `${num(l.qty)} × ${apart(l.name)}`).join(t("، ")) + (lines.length > 4 ? ` ${tf("و{items} كمان", { items: items(lines.length - 4) })}` : "")}>
              <GoTo to={`${HOME}/new?request=${a.id}`}>{t("جهّزها")}</GoTo>
            </Card>
          );
        })}</ul></Panel>
      )}
      {way.length > 0 && <Panel title={t("في الطريق")} side={can(DECIDE) && Number(open.data.value) > 0 && tf("بضاعتك اللي لسه ما وصلتش: {value}", { value: money(open.data.value!) })}>{list(way)}</Panel>}
      {gone.length > 0 && (
        <Panel title={own.past}>
          {list(gone)}
          {past.hasNextPage && <div className={cn(PAD, "border-t border-line")}><Button variant="outline" className="h-11 md:h-10" disabled={past.isFetchingNextPage} onClick={() => void past.fetchNextPage()}>{t("هات الأقدم")}</Button></div>}
        </Panel>
      )}
      {!open.data.items.length && !gone.length && !wanted.length && <Notice icon={<Truck className="size-8" aria-hidden />} title={t("لسه مفيش تحويلات")} text={t("لما تنقل بضاعة من مكان لمكان، هتلاقيها هنا.")} />}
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
