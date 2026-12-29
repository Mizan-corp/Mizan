import { useEffect, useState } from "react";
import { type UseMutationResult, useMutation, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus } from "lucide-react";
import { Button, ErrorBox, Select, Spinner, useToast } from "@/components/ui";
import { cn } from "@/lib/utils";
import { StillNeeded } from "@app/components/AmountInput";
import { useErpText } from "@app/lib/erpStrings";
import { type Hall, type HallTable, keys, setupApi } from "../setupApi";
import { Labelled, Panel, type PanelProps, Stepper, TextField, useCounts } from "./setupParts";

/** The side: a table by its id, new tables in the hall shown, or that hall's name (`hall`), or a new hall. */
export type TablePick = { table: string } | "add" | "hall" | "new";
const MOST = 200;

/** A change to the halls answers with all of them, as they are now. */
function useHalls<A>(branch: string, call: (a: A) => Promise<{ halls: Hall[] }>, done?: (halls: Hall[], a: A) => void) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: call, onSuccess: (out, a) => { qc.setQueryData(keys.halls(branch), out); done?.(out.halls, a); } });
}

const nextNumber = (halls: Hall[]) => Math.max(0, ...halls.flatMap((h) => h.tables).map((x) => (/^\d+$/.test(x.name) ? Number(x.name) : 0))) + 1;

function HowMany({ start, run }: { start: number; run: UseMutationResult<unknown, Error, number> }) {
  const { t, tf } = useErpText();
  const counts = useCounts();
  const [many, setMany] = useState(start);
  return (
    <div className="flex w-full flex-col gap-3">
      <div className="flex gap-3 max-sm:flex-col max-sm:items-center">
        <Stepper big value={many} onChange={setMany} min={1} max={MOST} label={t("عدد الترابيزات")} less={t("قلّل")} more={t("زوّد")} />
        <Button type="button" className="h-14 flex-1 text-base max-sm:w-full max-sm:flex-none" disabled={run.isPending} onClick={() => run.mutate(many)}>{run.isPending ? <Spinner /> : tf("اعمل {tables}", { tables: counts.tables(many) })}</Button>
      </div>
      {run.isError && <ErrorBox message={run.error.message} />}
    </div>
  );
}

export function TablesTab({ halls, branch, hall, pick, onHall, onPick }: {
  halls: Hall[]; branch: string; hall: Hall | undefined; pick: TablePick | null; onHall: (id: string) => void; onPick: (p: TablePick) => void;
}) {
  const { t, tf } = useErpText();
  const counts = useCounts();
  const make = useHalls(branch, (n: number) => setupApi.addTables(branch, null, n, t("الصالة")));
  if (!hall) {
    return (
      <div className="mx-auto flex max-w-md flex-col items-center gap-2 px-4 py-16 text-center">
        <h2 className="text-xl font-semibold">{t("عندك كام ترابيزة؟")}</h2>
        <p className="mb-4 text-muted-foreground">{t("هتترقم من 1، وكل واحدة 4 كراسي. تقدر تغيّر أي حاجة بعدين.")}</p>
        <HowMany start={12} run={make} />
      </div>
    );
  }
  const box = "flex min-h-24 flex-col items-center justify-center gap-0.5 rounded-xl border p-2 text-center outline-none hover:border-primary focus-visible:ring-[3px] focus-visible:ring-ring/40";
  return (
    <>
      <div className="flex gap-1 overflow-x-auto p-3 lg:px-4">
        {halls.map((h) => (
          <button key={h.id} type="button" aria-pressed={h.id === hall.id} onClick={() => onHall(h.id)}
                  className={cn("h-11 shrink-0 rounded-lg px-4 font-medium outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40", h.id === hall.id ? "bg-foreground text-background" : "hover:bg-accent")}>
            <bdi>{h.name}</bdi> <span className="num ms-1 text-sm opacity-75">{h.tables.length}</span>
          </button>
        ))}
        <Button type="button" variant="ghost" className="h-11 text-primary" onClick={() => onPick("new")}><Plus className="size-4" />{t("ضيف مكان")}</Button>
      </div>
      {!hall.tables.length && <p className="px-4 pb-2 text-sm text-muted-foreground">{t("لسه مفيش ترابيزات هنا.")}</p>}
      <div className="grid grid-cols-3 gap-3 p-3 pt-0 sm:grid-cols-4 lg:p-4 lg:pt-0 xl:grid-cols-6">
        {hall.tables.map((x) => {
          const on = typeof pick === "object" && pick?.table === x.id;
          return (
            <button key={x.id} type="button" aria-pressed={on} aria-label={tf("ترابيزة {name}، {chairs}", { name: x.name, chairs: counts.chairs(x.seats) })} onClick={() => onPick({ table: x.id })}
                    className={cn(box, "border-border bg-card", on && "border-primary bg-primary/8 ring-1 ring-primary")}>
              <b className={cn("num max-w-full font-bold wrap-break-word", x.name.length > 3 ? "text-lg leading-tight" : "text-3xl")} dir="auto">{x.name}</b>
              <span className="text-sm text-muted-foreground">{counts.chairs(x.seats)}</span>
            </button>
          );
        })}
        <button type="button" aria-pressed={pick === "add"} onClick={() => onPick("add")} className={cn(box, "border-dashed border-input font-medium text-primary")}><Plus className="size-6" />{t("ضيف ترابيزات")}</button>
      </div>
      <footer className="flex items-center justify-between gap-3 border-t border-border p-3 lg:px-4">
        <span className="text-sm text-muted-foreground max-sm:hidden">{t("دوس على ترابيزة تعدّلها.")}</span>
        <Button type="button" variant="outline" className="h-11 max-sm:w-full" onClick={() => onPick("hall")}><Pencil className="size-4" />{t("اسم المكان")}</Button>
      </footer>
    </>
  );
}

function AddPanel({ halls, hall, branch, onClose }: PanelProps & { halls: Hall[]; hall: Hall; branch: string }) {
  const { t, tf } = useErpText();
  const make = useHalls(branch, (n: number) => setupApi.addTables(branch, hall.id, n, hall.name), onClose);
  return <Panel title={t("ضيف ترابيزات")} sub={tf("في {hall}، من رقم {from}", { hall: hall.name, from: nextNumber(halls) })} onBack={onClose}><HowMany start={1} run={make} /></Panel>;
}

function HallPanel({ hall, branch, onDirty, onClose, onHall }: PanelProps & { hall: Hall | null; branch: string; onHall: (id: string | null) => void }) {
  const { t, tf } = useErpText();
  const counts = useCounts();
  const { toast } = useToast();
  const [name, setName] = useState(hall?.name ?? "");
  const dirty = name !== (hall?.name ?? "");
  useEffect(() => { onDirty(dirty); return () => onDirty(false); }, [dirty, onDirty]);
  const save = useHalls(branch, (n: string) => (hall ? setupApi.renameHall(hall.id, n) : setupApi.addHall(branch, n)), (halls, n) => {
    toast("success", tf("«{name}» اتحفظ", { name: n }));
    if (!hall) onHall(halls.find((h) => h.name === n)?.id ?? null);
    onDirty(false);
    onClose();
  });
  const remove = useHalls(branch, () => setupApi.removeHall(hall!.id), () => { toast("success", tf("«{name}» اتشال", { name: hall!.name })); onHall(null); onDirty(false); onClose(); });
  const failed = save.error ?? remove.error;
  const ready = !!name.trim() && dirty && !save.isPending;
  return (
    <Panel title={hall?.name ?? t("مكان جديد")} sub={hall ? (hall.tables.length ? counts.tables(hall.tables.length) : t("لسه مفيش ترابيزات")) : undefined} onBack={onClose} onSubmit={() => { if (ready) save.mutate(name.trim()); }} foot={(
      <>
        {failed && <ErrorBox message={failed.message} />}
        {hall && !hall.tables.length && <Button type="button" variant="outline" className="h-11" disabled={remove.isPending} onClick={() => remove.mutate(undefined)}>{t("شيل المكان")}</Button>}
        <Button type="submit" className="h-12 text-base" disabled={!ready}>{save.isPending ? <Spinner /> : t("احفظ")}</Button>
      </>
    )}>
      <TextField label={t("الاسم")} value={name} onChange={setName} maxLength={64} placeholder={hall ? undefined : t("مثلًا: التراس")} autoFocus={!hall} />
    </Panel>
  );
}

function TablePanel({ table, hall, halls, branch, onDirty, onClose, onHall }: PanelProps & { table: HallTable; hall: Hall; halls: Hall[]; branch: string; onHall: (id: string | null) => void }) {
  const { t, tf } = useErpText();
  const { toast } = useToast();
  const [name, setName] = useState(table.name);
  const [seats, setSeats] = useState(table.seats);
  const [place, setPlace] = useState(hall.id);
  const dirty = name !== table.name || seats !== table.seats || place !== hall.id;
  useEffect(() => { onDirty(dirty); return () => onDirty(false); }, [dirty, onDirty]);
  const save = useHalls(branch, () => setupApi.saveTable(table.id, { name: name.trim(), seats, hall_id: place }), () => {
    toast("success", tf("ترابيزة {name} اتحفظت", { name: name.trim() }));
    onHall(place);
    onDirty(false);
    onClose();
  });
  const remove = useHalls(branch, () => setupApi.removeTable(table.id), () => { toast("success", tf("ترابيزة {name} اتشالت", { name: table.name })); onDirty(false); onClose(); });
  const move = useHalls(branch, (order: string[]) => setupApi.orderTables(hall.id, order));
  const ids = hall.tables.map((x) => x.id);
  const at = ids.indexOf(table.id);
  const swap = (by: number) => { const next = [...ids]; [next[at], next[at + by]] = [next[at + by], next[at]]; move.mutate(next); };
  const failed = save.error ?? remove.error ?? move.error;
  return (
    <Panel title={tf("ترابيزة {name}", { name: table.name })} sub={<bdi>{hall.name}</bdi>} onBack={onClose} onSubmit={() => { if (dirty && name.trim() && !save.isPending) save.mutate(undefined); }} foot={(
      <>
        {failed && <ErrorBox message={failed.message} />}
        <Button type="button" variant="outline" className="h-11" disabled={remove.isPending} onClick={() => remove.mutate(undefined)}>{t("شيل الترابيزة")}</Button>
        <Button type="submit" className="h-12 text-base" disabled={!dirty || !name.trim() || save.isPending}>{save.isPending ? <Spinner /> : t("احفظ")}</Button>
        <StillNeeded items={[!name.trim() && "رقم أو اسم للترابيزة"]} />
      </>
    )}>
      <TextField label={t("الرقم أو الاسم")} value={name} onChange={setName} maxLength={32} />
      <div className="flex flex-col gap-1.5"><span className="text-sm font-medium" aria-hidden>{t("الكراسي")}</span><Stepper value={seats} onChange={setSeats} min={1} max={99} label={t("الكراسي")} less={t("كرسي أقل")} more={t("كرسي كمان")} /></div>
      {halls.length > 1 && <Labelled label={t("المكان")}>{(id) => <Select id={id} className="h-11" value={place} onChange={(e) => setPlace(e.target.value)}>{halls.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</Select>}</Labelled>}
      {ids.length > 1 && (
        <div role="group" aria-label={t("ترتيبها على الشاشة")} className="flex flex-col gap-1.5">
          <span className="text-sm font-medium" aria-hidden>{t("ترتيبها على الشاشة")}</span>
          <div className="flex gap-2">
            <Button type="button" variant="outline" className="h-11 flex-1" disabled={at <= 0 || move.isPending} onClick={() => swap(-1)}>{t("قدّمها")}</Button>
            <Button type="button" variant="outline" className="h-11 flex-1" disabled={at === ids.length - 1 || move.isPending} onClick={() => swap(1)}>{t("أخّرها")}</Button>
          </div>
        </div>
      )}
    </Panel>
  );
}

export function TablesSide({ pick, hall, ...rest }: PanelProps & { pick: TablePick; hall: Hall; halls: Hall[]; branch: string; onHall: (id: string | null) => void }) {
  if (pick === "add") return <AddPanel key={hall.id} hall={hall} {...rest} />;
  if (pick === "hall" || pick === "new") return <HallPanel key={pick === "new" ? pick : hall.id} hall={pick === "new" ? null : hall} {...rest} />;
  const table = hall.tables.find((x) => x.id === pick.table);
  return table ? <TablePanel key={table.id} table={table} hall={hall} {...rest} /> : null;
}
