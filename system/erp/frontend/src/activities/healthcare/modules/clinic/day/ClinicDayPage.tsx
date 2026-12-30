/**
 * PAGE CONTRACT
 * Page: يوم العيادة (/clinic/day)
 * User: الاستقبال، وأي حد في العيادة يشوفها
 * Purpose: ناس النهارده في فرع واحد بالترتيب اللي يهم: مين خلص وعليه حساب، مين مستني، مين عند الدكتور، مين لسه ما وصلش. كل صف ليه زرار
 * واحد، خطوته الجاية. الدفع والمعاد الجاي خطوة واحدة.
 */
import { type ReactNode, useEffect, useState } from "react";
import { CalendarPlus, ChevronDown, UserRoundPlus, X } from "lucide-react";
import { useBranch } from "@app/components/AppShell";
import { Button, ErrorBox, Spinner } from "@/components/ui";
import { D, longDate } from "@/lib/format";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { useClinicPerms } from "../permissions";
import AddPerson from "./AddPerson";
import PayPanel from "./PayPanel";
import PersonPanel from "./PersonPanel";
import { PICKED } from "./PickTime";
import { type DayRow, doctorKey } from "./types";
import { sendStep, useChange, useDay } from "./useDay";
import { clockOf, hour, lasting, oclock, shortName, useSay } from "./words";

const SOON = 120; // minutes: who comes later than that is folded
const LEAST = 4;

const minutesOf = (at: string): number | null => (/^\d{2}:\d{2}$/.test(at) ? Number(at.slice(0, 2)) * 60 + Number(at.slice(3)) : null);

export default function ClinicDayPage() {
  const { L } = useSay();
  const cur = useCurrency();
  const perms = useClinicPerms();
  const { branchId } = useBranch();
  const { data, dataUpdatedAt, isPending, error, refetch } = useDay(branchId);
  const [doctor, setDoctor] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [adding, setAdding] = useState<"now" | "later" | null>(null);
  const [unfolded, setUnfolded] = useState<Record<string, boolean>>({});
  const step = useChange(sendStep, ({ row, status }) => status === "waiting" ? L(`${row.name} في الانتظار`, `${row.name} is waiting`) : L(`${row.name} عند الدكتور`, `${row.name} is with the doctor`));

  if (error) return <div className="p-4 md:p-6"><ErrorBox message={error.message} onRetry={() => void refetch()} /></div>;
  if (isPending) return <div className="flex justify-center p-12 text-muted"><Spinner /></div>;

  const sinceThen = Date.now() - dataUpdatedAt;
  const now = new Date(data.now).getTime() + sinceThen;
  const clock = (minutesOf(clockOf(data.now)) ?? 0) + Math.floor(sinceThen / 60_000);
  const rows = doctor ? data.rows.filter((r) => doctorKey(r) === doctor) : data.rows;
  const inside = new Map(data.rows.filter((r) => r.status === "in_consultation").map((r) => [doctorKey(r), r]));
  const owes = (r: DayRow) => r.status === "completed" && perms.billing && (r.fee === null && !r.lines.length ? true : D(r.left).gt(0));
  const since = (r: DayRow) => (r.since ? Math.max(0, (now - new Date(r.since).getTime()) / 60_000) : null);
  const byWait = (a: DayRow, b: DayRow) => (a.since ?? "9").localeCompare(b.since ?? "9") || a.at.localeCompare(b.at);
  const pay = rows.filter(owes).sort(byWait);
  const waiting = rows.filter((r) => r.status === "waiting" && r.waits).sort(byWait);
  const busy = rows.filter((r) => r.status === "in_consultation").sort(byWait);
  const coming = rows.filter((r) => r.status === "scheduled" || (r.status === "waiting" && !r.waits));
  const done = rows.filter((r) => r.status === "completed" && !owes(r));
  const near = coming.filter((r, i) => i < LEAST || (minutesOf(r.at) ?? 0) <= clock + SOON);
  const later = coming.slice(near.length);
  const open = rows.find((r) => r.id === openId) ?? null;
  const paying = !!open && owes(open);

  const row = (r: DayRow) => {
    const waited = since(r), late = r.status === "scheduled" && r.waits ? clock - (minutesOf(r.at) ?? clock) : 0;
    const when = r.status === "scheduled" ? oclock(r.at)
      : r.status === "completed" ? (r.since ? L(`خلص ${hour(r.since)}`, `Ended ${hour(r.since)}`) : "") : waited === null ? "" : waited < 1 ? L("دلوقتي", "just now") : L(`من ${lasting(waited, L)}`, `${lasting(waited, L)}`);
    const about = [
      r.doctor_name, r.department,
      r.status === "waiting" && (r.at ? L(`معاد ${oclock(r.at)}`, `at ${oclock(r.at)}`) : L("من غير معاد", "walk-in")),
      r.status !== "completed" && D(r.paid).gt(0) && L(`دفع ${moneyIn(r.paid, cur)}`, `paid ${moneyIn(r.paid, cur)}`),
    ].filter(Boolean).join(" · ");
    const next = r.status === "waiting" || (r.status === "scheduled" && !r.waits); // the doctor is their next step
    const ahead = next ? inside.get(doctorKey(r)) : undefined;
    let action: ReactNode = null;
    if (owes(r) && openId === r.id) action = r.left !== null && <strong className="num shrink-0 font-semibold">{moneyIn(r.left, cur)}</strong>;
    else if (owes(r)) action = <Button variant="outline" className="h-11 font-semibold" onClick={() => setOpenId(r.id)}>{r.left === null ? L("حصّل", "Take payment") : L(`حصّل ${moneyIn(r.left, cur)}`, `Take ${moneyIn(r.left, cur)}`)}</Button>;
    else if (ahead) action = <span className="text-sm text-muted">{L(`بعد ${shortName(ahead.name)}`, `After ${shortName(ahead.name)}`)}</span>;
    else if (next && perms.queue) action = <Button variant="outline" className="h-11 font-semibold" disabled={step.isPending} onClick={() => step.mutate({ row: r, status: "in_consultation" })}>{L("دخّل للدكتور", "Send in")}</Button>;
    else if (r.status === "scheduled" && perms.queue) action = <Button variant="outline" className="h-11 font-semibold" disabled={step.isPending} onClick={() => step.mutate({ row: r, status: "waiting" })}>{L("سجّل الوصول", "Arrived")}</Button>;
    return (
      <li key={r.id} className={`flex items-center gap-3 border-b border-line px-4 py-3 last:border-b-0 ${openId === r.id ? "bg-secondary shadow-[inset_3px_0_0_var(--primary)] rtl:shadow-[inset_-3px_0_0_var(--primary)]" : ""}`}>
        {when && <span className={`w-28 shrink-0 max-md:hidden ${r.status === "scheduled" ? "num font-semibold" : "text-sm text-muted"}`}>{when}</span>}
        <div className="min-w-0 flex-1">
          <button type="button" className="font-semibold underline-offset-4 hover:underline max-md:py-1" aria-expanded={openId === r.id} onClick={() => setOpenId(openId === r.id ? null : r.id)}>{r.name}</button>
          <p className="text-sm text-muted">{when && <span className="md:hidden">{when} · </span>}{about}</p>
          {late > 0 && <p className="text-sm font-medium text-warning-ink">{L(`فات معاده ${lasting(late, L)}`, `${lasting(late, L)} late`)}</p>}
        </div>
        {action}
      </li>
    );
  };
  const fold = (key: string, name: string, items: DayRow[]) => (
    <>
      <button type="button" className="flex min-h-12 w-full items-center justify-between px-4 text-start text-sm text-muted" aria-expanded={!!unfolded[key]} onClick={() => setUnfolded({ ...unfolded, [key]: !unfolded[key] })}>
        {name}<ChevronDown size={18} aria-hidden className={unfolded[key] ? "rotate-180" : ""} />
      </button>
      {unfolded[key] && <ul className="border-t border-line">{items.map(row)}</ul>}
    </>
  );
  const group = (title: string, items: DayRow[], more?: ReactNode) => !!(items.length || more) && (
    <section className="mt-5">
      <h2 className="mb-2 px-1 font-semibold">{title} <span className="num ms-1 text-sm font-normal text-muted">{items.length || ""}</span></h2>
      <div className="overflow-hidden rounded-xl border border-line bg-card"><ul>{items.map(row)}</ul>{more}</div>
    </section>
  );
  const queue = (key: string) => data.rows.filter((r) => r.status === "waiting" && doctorKey(r) === key).length;
  const close = () => setOpenId(null);
  const book = (main: boolean, className: string) => perms.manage && (
    <>
      <Button variant="outline" className={`h-11 ${className}`} onClick={() => setAdding("later")}><CalendarPlus size={18} aria-hidden />{L("احجز معاد", "Book")}</Button>
      <Button variant={main ? "default" : "outline"} className={`h-11 ${className} max-md:flex-1`} onClick={() => setAdding("now")}><UserRoundPlus size={18} aria-hidden />{L("مريض من غير معاد", "Walk-in")}</Button>
    </>
  );

  return (
    <div className="mx-auto max-w-6xl p-4 md:p-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div><h1 className="text-2xl font-semibold">{L("يوم العيادة", "Today at the clinic")}</h1><p className="text-sm text-muted">{longDate(data.date)}</p></div>
        <div className="flex gap-2 max-md:hidden">{book(!open, "")}</div>
      </header>
      {data.doctors.length > 1 && (
        <div role="group" aria-label={L("الدكاترة", "Doctors")} className="-mx-4 mt-4 flex gap-2 overflow-x-auto px-4 pb-1 md:mx-0 md:flex-wrap md:px-0">
          <Button variant="outline" className={`h-11 shrink-0 font-normal ${PICKED}`} aria-pressed={doctor === null} onClick={() => setDoctor(null)}>{L("كل الدكاترة", "All doctors")}</Button>
          {data.doctors.map((d) => {
            const key = doctorKey(d), n = queue(key);
            return <Button key={key} variant="outline" className={`h-11 shrink-0 font-normal ${PICKED}`} aria-pressed={doctor === key} onClick={() => { setDoctor(doctor === key ? null : key); close(); }}>{d.name}{n > 0 && <span className="text-xs text-muted">{L(`${n} في الانتظار`, `${n} waiting`)}</span>}</Button>;
          })}
        </div>
      )}
      <div className={open ? "items-start gap-5 lg:grid lg:grid-cols-[minmax(0,1fr)_23rem]" : ""}>
        <div>
          {!rows.length && <p className="mt-8 rounded-xl border border-line bg-card px-4 py-10 text-center text-muted">{L("محدش محجوز النهارده.", "Nobody is booked today.")}</p>}
          {group(L("خلصوا الكشف وباقي الحساب", "Finished, still to pay"), pay)}
          {group(L("في الانتظار", "Waiting"), waiting)}
          {group(L("عند الدكتور", "With the doctor"), busy)}
          {group(coming.some((r) => r.waits) ? L("لسه ما وصلوش", "Still to come") : L("لسه ما دخلوش", "Not seen yet"), near, later.length > 0 && <div className="border-t border-line">{fold("later", L(`كمان ${later.length} من الساعة ${oclock(later[0].at)}`, `${later.length} more from ${oclock(later[0].at)}`), later)}</div>)}
          {!!done.length && <div className="mt-5 overflow-hidden rounded-xl border border-line bg-card">{fold("done", perms.billing ? L(`خلصوا ودفعوا: ${done.length}`, `Finished and paid: ${done.length}`) : L(`خلصوا: ${done.length}`, `Finished: ${done.length}`), done)}</div>}
        </div>
        {open && (
          <Beside title={open.name} onClose={close}>
            {paying ? <PayPanel key={open.id} row={open} branch={branchId} today={data.date} onDone={close} /> : <PersonPanel key={open.id} row={open} today={data.date} mayBook={perms.manage} onDone={close} />}
          </Beside>
        )}
      </div>
      {perms.manage && !open && <div className="sticky bottom-0 -mx-4 -mb-4 mt-6 flex gap-2 border-t border-line bg-card p-3 md:hidden">{book(true, "")}</div>}
      {adding && <AddPerson now={adding === "now"} waits={data.waits} doctors={data.doctors} doctor={doctor} today={data.date} warehouse_id={branchId} onClose={() => setAdding(null)} />}
    </div>
  );
}

/** Next to the list on a wide screen, over it on a phone. */
function Beside({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const { L } = useSay();
  useEffect(() => {
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [onClose]);
  return (
    <>
      <div className="fixed inset-0 z-40 bg-black/50 lg:hidden" onClick={onClose} aria-hidden />
      <section aria-label={title} className="overflow-y-auto scroll-pb-24 border-line bg-card max-lg:fixed max-lg:inset-x-0 max-lg:bottom-0 max-lg:z-50 max-lg:max-h-[88dvh] max-lg:rounded-t-2xl lg:sticky lg:top-4 lg:mt-5 lg:rounded-xl lg:border">
        <header className="flex items-center justify-between gap-2 py-2 pe-2 ps-4">
          <h2 className="text-lg font-semibold">{title}</h2>
          <Button variant="ghost" className="size-11 p-0" aria-label={L("اقفل", "Close")} onClick={onClose}><X size={20} aria-hidden /></Button>
        </header>
        {children}
      </section>
    </>
  );
}
