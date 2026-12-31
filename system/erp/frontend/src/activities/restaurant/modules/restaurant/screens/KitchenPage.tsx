// The kitchen's screen, read from two metres: what to make, oldest first, and one button that says it's ready.
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Ban, Check, Search, Undo2 } from "lucide-react";
import { buttonVariants } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { Button, ErrorBox, Input, Modal, useToast } from "@/components/ui";
import { cn } from "@/lib/utils";
import { formatTime, qty } from "@/lib/format";
import { useBranch } from "@app/components/AppShell";
import { useErpText } from "@app/lib/erpStrings";
import { DISH_WORDS } from "../restaurantStrings";
import { useTenantNav } from "@app/lib/tenant";
import { Stale, Tab, Tabs, useLineWords, useOrderWords } from "../components/orderParts";
import { type Kitchen as Waiting, liveKeys, onPaper, onScreen, ordersApi, type Ticket, useKitchen, useMenu, useStations } from "../ordersApi";
import { keys, setupApi } from "../setupApi";

function Card({ ticket, now, onDone }: { ticket: Ticket; now: string; onDone: () => void }) {
  const { t, tf } = useErpText();
  const words = useOrderWords();
  const line = useLineWords();
  const name = words.title(ticket);
  return (
    <article aria-label={name} className="overflow-hidden rounded-2xl border border-input bg-card">
      <header className="flex items-center justify-between gap-2 bg-foreground px-4 py-2 text-background">
        <div className="min-w-0">
          <h2 className="truncate text-2xl leading-snug font-bold lg:text-3xl">{name}</h2>
          {ticket.call_out && <p className="text-lg font-semibold wrap-break-word lg:text-xl"><bdi>{ticket.call_out}</bdi></p>}
        </div>
        <b className="shrink-0 text-lg lg:text-2xl">{words.since(ticket.sent_at, now)}</b>
      </header>
      {ticket.added && <p className="bg-warning-loud px-4 py-1.5 text-lg font-bold text-warning-ink lg:text-xl">{t("زيادة على الطلب")}</p>}
      <ul className="divide-y divide-border px-4 py-1">
        {ticket.lines.map((x) => {
          const more = line.under(x.options, x.note);
          return (
            <li key={x.id} className="flex gap-3.5 py-2 leading-tight">
              <b className={cn("num min-w-7 text-center text-3xl lg:text-4xl", x.cancelled && "text-muted-foreground line-through decoration-4")}>{qty(x.qty)}</b>
              <span className="min-w-0 flex-1">
                <strong className={cn("block text-2xl wrap-break-word lg:text-[1.75rem]", x.cancelled && "text-muted-foreground line-through decoration-4")}><bdi>{line.dish(x)}</bdi></strong>
                {more && <em className="block text-lg font-semibold not-italic wrap-break-word lg:text-[1.375rem]"><bdi>{more}</bdi></em>}
                {x.cancelled && <span className="mt-1 inline-block rounded-md bg-destructive px-3 text-lg font-bold text-destructive-foreground lg:text-[1.375rem]">{t("اتلغى")}</span>}
              </span>
            </li>
          );
        })}
      </ul>
      <button type="button" aria-label={tf("{name} جاهز", { name })} onClick={onDone}
              className="flex min-h-16 w-full items-center justify-center gap-2.5 border-t border-input bg-primary/8 text-2xl font-bold text-primary outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset active:bg-primary active:text-primary-foreground">
        <Check className="size-7" aria-hidden />{t("جاهز")}
      </button>
    </article>
  );
}

/** «صنف خلص»: the cook says it here, and the waiters' menu stops offering it. */
function RanOut({ branch, onClose }: { branch: string; onClose: () => void }) {
  const { t, tf, named } = useErpText(DISH_WORDS);
  const { toast } = useToast();
  const qc = useQueryClient();
  const menu = useMenu(branch);
  const [find, setFind] = useState("");
  const say = useMutation({
    mutationFn: ({ id, out }: { id: string; out: boolean }) => setupApi.soldOut(id, branch, out),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.menu(branch) }),
    onError: (e) => toast("error", (e as Error).message),
  });
  const want = find.trim().toLowerCase();
  const dishes = (menu.data?.dishes ?? []).filter((d) => !want || d.name.toLowerCase().includes(want) || d.name_en?.toLowerCase().includes(want))
    .sort((a, b) => Number(b.sold_out) - Number(a.sold_out));
  return (
    <Modal open onClose={onClose} title={t("إيه اللي خلص؟")}>
      <div className="relative mb-2">
        <Search aria-hidden className="pointer-events-none absolute start-3 top-3.5 size-5 text-muted-foreground" />
        <Input type="search" className="h-12 ps-10 text-lg" placeholder={t("دوّر على صنف")} aria-label={t("دوّر على صنف")} value={find} onChange={(e) => setFind(e.target.value)} />
      </div>
      {menu.isError && !menu.data ? <ErrorBox message={(menu.error as Error).message} onRetry={() => void menu.refetch()} /> : (
        <ul className="divide-y divide-border">
          {dishes.map((d) => {
            const name = named(d.name, d.name_en);
            return (
              <li key={d.id} className="flex min-h-16 items-center gap-3 py-2">
                <span className="min-w-0 flex-1"><strong className={cn("block text-lg wrap-break-word", d.sold_out && "text-muted-foreground line-through")}><bdi>{name}</bdi></strong></span>
                <Button type="button" variant="outline" className="h-12 px-4 text-base" disabled={say.isPending} aria-label={tf(d.sold_out ? "{name} رجع تاني" : "{name} خلص", { name })}
                        onClick={() => say.mutate({ id: d.id, out: !d.sold_out })}>{d.sold_out ? t("رجع تاني") : t("خلص")}</Button>
              </li>
            );
          })}
          {menu.data && !dishes.length && <li className="py-8 text-center text-muted-foreground">{t("مفيش صنف بالاسم ده.")}</li>}
        </ul>
      )}
    </Modal>
  );
}

const columns = () => (window.innerWidth >= 1300 ? 4 : window.innerWidth >= 1000 ? 3 : window.innerWidth >= 640 ? 2 : 1);

function Wall({ branch, station }: { branch: string; station: string | null }) {
  const { t, tf } = useErpText();
  const words = useOrderWords();
  const { toast } = useToast();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { tenantTo } = useTenantNav();
  const live = useKitchen(branch, station);
  const stations = useStations(branch);
  const [ranOut, setRanOut] = useState(false);
  const [cols, setCols] = useState(columns);
  useEffect(() => { const fit = () => setCols(columns()); addEventListener("resize", fit); return () => removeEventListener("resize", fit); }, []);
  const key = liveKeys.kitchen(branch, station);
  const say = useMutation({
    networkMode: "always",
    mutationFn: ({ id, done }: { id: string; done: boolean }) => (done ? ordersApi.done(id) : ordersApi.callBack(id)),
    onMutate: ({ id, done }) => {
      if (done) qc.setQueryData<Waiting>(key, (d) => d && { ...d, tickets: d.tickets.filter((x) => x.id !== id), last: d.tickets.find((x) => x.id === id) ?? d.last });
    },
    onError: (e) => toast("error", (e as Error).message),
    onSettled: () => qc.invalidateQueries({ queryKey: ["restaurant", "kitchen", branch] }),
  });
  if (live.isError && !live.data) return <ErrorBox message={(live.error as Error).message} onRetry={() => void live.refetch()} />;
  if (!live.data) return <Skeleton className="h-96 w-full rounded-xl" />;
  const { now, tickets, last } = live.data;
  const screens = (stations.data?.stations ?? []).filter((s) => onScreen(s.how));
  const here = screens.find((s) => s.id === station);
  const none = stations.data && !screens.length;
  const wide = "h-12 px-4 text-base max-lg:h-11 max-lg:min-w-0 max-lg:flex-1 max-lg:px-2 max-lg:text-sm";
  return (
    <div className="flex min-h-full flex-col">
      <header className="flex min-h-19 flex-wrap items-center gap-x-3 gap-y-2 py-2">
        <Link to={tenantTo("/")} aria-label={t("ارجع")} className="grid size-11 place-items-center rounded-lg outline-none hover:bg-card focus-visible:ring-[3px] focus-visible:ring-ring/40"><ArrowRight className="size-7 ltr:rotate-180" /></Link>
        <h1 className="text-2xl font-bold lg:text-3xl"><bdi>{here?.name ?? t("المطبخ")}</bdi></h1>
        <span className="flex-1 text-lg text-muted-foreground lg:text-xl">{tickets.length > 0 && words.orders(tickets.length)}</span>
        <time className="num text-2xl font-bold lg:order-last lg:text-4xl">{formatTime(now)}</time>
        <div className="flex gap-2 max-lg:w-full">
          {last && <Button type="button" variant="outline" className={wide} disabled={say.isPending} onClick={() => say.mutate({ id: last.id, done: false })}><Undo2 className="size-5 shrink-0" aria-hidden /><span className="truncate">{tf("رجّع {name}", { name: words.title(last) })}</span></Button>}
          <Button type="button" variant="outline" className={wide} onClick={() => setRanOut(true)}><Ban className="size-5 shrink-0" aria-hidden />{t("صنف خلص")}</Button>
        </div>
      </header>
      {!live.reachable && <div className="mb-3 overflow-hidden rounded-xl text-lg"><Stale said="مفيش نت، والطلبات الجديدة مش بتوصل. آخر حاجة وصلت {time}." now={now} /></div>}
      {screens.length > 1 && (
        <div className="mb-3"><Tabs label={t("أماكن التجهيز")}>
          <Tab on={!here} onPick={() => navigate(tenantTo("/restaurant/kitchen"))}>{t("الكل")}</Tab>
          {screens.map((s) => <Tab key={s.id} on={here?.id === s.id} onPick={() => navigate(tenantTo(`/restaurant/kitchen/${s.id}`))}><bdi>{s.name}</bdi></Tab>)}
        </Tabs></div>
      )}
      {tickets.length ? (
        <div className="grid items-start gap-3.5" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}>
          {Array.from({ length: cols }, (_, c) => (
            <div key={c} className="grid gap-3.5">
              {tickets.filter((_, i) => i % cols === c).map((k) => <Card key={k.id} ticket={k} now={now} onDone={() => say.mutate({ id: k.id, done: true })} />)}
            </div>
          ))}
        </div>
      ) : (
        <div className="m-auto grid justify-items-center gap-5 py-24 text-center">
          <p className="text-2xl font-semibold text-muted-foreground">{none ? t("الطلبات مش بتوصل على شاشة في الفرع ده.") : t("مفيش طلبات دلوقتي.")}</p>
          {none && stations.data.stations.some((s) => onPaper(s.how)) && <Link to={tenantTo("/print")} className={buttonVariants({ className: "h-12 px-5 text-base" })}>{t("افتح صفحة الطباعة")}</Link>}
        </div>
      )}
      {ranOut && <RanOut branch={branch} onClose={() => setRanOut(false)} />}
    </div>
  );
}

export default function KitchenPage() {
  const { t } = useErpText();
  const { station } = useParams();
  const { branchId, noBranch } = useBranch();
  return (
    <div className="fixed inset-0 z-40 overflow-y-auto bg-background px-2.5 pb-4 text-foreground lg:px-4">
      {noBranch ? <ErrorBox message={t("محدش حدد لك فرع. اطلبه من المدير.")} /> : !branchId ? <Skeleton className="h-96 w-full rounded-xl" />
        : <Wall key={`${branchId}/${station}`} branch={branchId} station={station ?? null} />}
    </div>
  );
}
