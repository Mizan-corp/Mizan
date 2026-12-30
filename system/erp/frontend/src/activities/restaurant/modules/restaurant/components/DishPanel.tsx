import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { Button, ConfirmDialog, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { AmountInput, StillNeeded } from "@app/components/AmountInput";
import { SampleTag } from "@app/components/SampleTag";
import { ProductPictureField } from "@activities/general/modules/inventory/components/ProductPicture";
import { useErpText } from "@app/lib/erpStrings";
import { DISH_WORDS } from "../restaurantStrings";
import { anyEnglish, dishBody, dishProblems, enBehind, type GroupForm, newGroup, openDish, row, type Row } from "../dishForm";
import { type Dish, type Menu, setupApi, type Station } from "../setupApi";
import { Labelled, Panel, type PanelProps, TextField, Tick, useCounts } from "./setupParts";

/** Said, and nothing more: the dish is saved with the English name it has. */
function EnBehind() {
  const { t } = useErpText();
  return <p role="status" className="pt-1 text-sm text-muted-foreground">{t("راجع الاسم بالإنجليزي، العربي اتغيّر")}</p>;
}

function Rows({ rows, onChange, name, adds, more, english }: {
  rows: Row[]; onChange: (rows: Row[]) => void; name: string; adds?: boolean; more: string; english: boolean;
}) {
  const { t, tf } = useErpText();
  const set = (key: string, change: Partial<Row>) => onChange(rows.map((r) => (r.key === key ? { ...r, ...change } : r)));
  return (
    <div className="flex flex-col gap-2">
      <ul className="flex flex-col gap-2">
        {rows.map((r) => (
          <li key={r.key} className="grid grid-cols-[minmax(0,1fr)_6.5rem_2.75rem] items-start gap-2">
            <Input className="h-11" dir="auto" aria-label={name} value={r.name} onChange={(e) => set(r.key, { name: e.target.value })} />
            <div className="relative isolate">
              {adds && <span aria-hidden className="pointer-events-none absolute left-3 top-0 z-10 leading-[2.75rem] text-muted-foreground">+</span>}
              <AmountInput quiet dir="ltr" className={adds ? "h-11 pl-7" : "h-11"} placeholder="0" value={r.price} onChange={(price) => set(r.key, { price })}
                           aria-label={tf(adds ? "بيزود كام: {name}" : "سعر {name}", { name: r.name || name })} />
            </div>
            <Button type="button" variant="ghost" className="size-11 px-0!" aria-label={tf("شيل {name}", { name: r.name || name })} onClick={() => onChange(rows.filter((x) => x.key !== r.key))}><X className="size-5" /></Button>
            {english && (
              <div className="col-span-2">
                <Input className="h-11 text-sm" dir="ltr" maxLength={64} aria-label={tf("{name}: الاسم بالإنجليزي", { name: r.name || name })} placeholder={t("الاسم بالإنجليزي (اختياري)")} value={r.name_en} onChange={(e) => set(r.key, { name_en: e.target.value })} />
                {enBehind(r) && <EnBehind />}
              </div>
            )}
          </li>
        ))}
      </ul>
      <Button type="button" variant="ghost" className="h-11 w-fit px-2 text-primary" onClick={() => onChange([...rows, row()])}><Plus className="size-5" />{more}</Button>
    </div>
  );
}

/** «حطها على أصناف تانية»: which dishes a group is on. */
function ShareDialog({ group, menu, onClose, onDone }: { group: { id: string; name: string }; menu: Menu; onClose: () => void; onDone: (on: Set<string>) => void }) {
  const { t, tf, named } = useErpText();
  const counts = useCounts();
  const [on, setOn] = useState(() => new Set(menu.groups.find((g) => g.id === group.id)?.dishes));
  const save = useMutation({ mutationFn: () => setupApi.putGroupOn(group.id, [...on]), onSuccess: () => onDone(on) });
  // The sections it is on already come first: with 12 of them, what is ticked would be far below.
  const [first] = useState(() => new Set(menu.dishes.filter((d) => on.has(d.id)).map((d) => d.section_id)));
  const sections = [...menu.sections.map((s) => ({ id: s.id as string | null, name: named(s.name, s.name_en) })), { id: null, name: t("من غير قسم") }]
    .sort((a, b) => Number(first.has(b.id)) - Number(first.has(a.id)));
  return (
    <Modal open onClose={onClose} title={tf("«{name}» على أنهي أصناف؟", { name: named(group.name, menu.groups.find((g) => g.id === group.id)?.name_en) })}>
      <div className="flex flex-col gap-4">
        <div className="max-h-[55vh] overflow-y-auto">
          {sections.map((s) => {
            const dishes = menu.dishes.filter((d) => d.section_id === s.id);
            return dishes.length > 0 && (
              <section key={s.id ?? "none"} className="mb-3">
                <h3 className="py-1 text-sm font-semibold text-muted-foreground"><bdi>{s.name}</bdi></h3>
                {dishes.map((d) => <Tick key={d.id} title={named(d.name, d.name_en)} checked={on.has(d.id)} onChange={(yes) => setOn((was) => { const now = new Set(was); if (yes) now.add(d.id); else now.delete(d.id); return now; })} />)}
              </section>
            );
          })}
        </div>
        {save.isError && <ErrorBox message={(save.error as Error).message} />}
        <Button type="button" className="h-12 w-full text-base" disabled={save.isPending} onClick={() => save.mutate()}>{save.isPending ? <Spinner /> : tf("حطها على {dishes}", { dishes: counts.dishes(on.size) })}</Button>
      </div>
    </Modal>
  );
}

export function DishPanel({ dish, menu, stations, branch, branchName, onDirty, onClose }: PanelProps & {
  dish: Dish; menu: Menu; stations: Station[]; branch: string;
  /** Said beside what is this branch's only; null when there is one branch. */
  branchName: string | null;
}) {
  const { t, tf, named, en } = useErpText(DISH_WORDS);
  const called = named(dish.name, dish.name_en);
  const counts = useCounts();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [form, setForm] = useState(() => openDish(dish, menu));
  // Most menus have no English: its boxes stay behind one press, unless the dish has some already.
  const [english, setEnglish] = useState(() => en || anyEnglish(form));
  const [file, setFile] = useState<File | null>(null);
  const [changed, setChanged] = useState(false);
  const [sharing, setSharing] = useState<GroupForm | null>(null);
  const [removing, setRemoving] = useState(false);
  const dirty = changed || !!file;
  useEffect(() => { onDirty(dirty); return () => onDirty(false); }, [dirty, onDirty]);
  const reload = () => qc.invalidateQueries({ queryKey: ["restaurant"] });
  const set = (change: Partial<typeof form>) => { setForm((f) => ({ ...f, ...change })); setChanged(true); };
  const setGroup = (key: string, change: Partial<GroupForm>) => set({ groups: form.groups.map((g) => (g.key === key ? { ...g, ...change } : g)) });
  const several = stations.length > 1;
  const problems = dishProblems(form);
  const save = useMutation({
    mutationFn: async () => {
      await setupApi.saveDish(dish.id, dishBody(form, branch, several));
      if (!file) return null;
      return setupApi.picture(dish.id, file).then(() => null, (e: Error) => e.message);
    },
    onSuccess: (why) => {
      reload();
      if (why) toast("warning", tf("الصنف اتحفظ، بس الصورة لأ: {why}", { why }));
      else toast("success", tf("«{name}» اتحفظ", { name: form.name.trim() }));
      onDirty(false);
      onClose();
    },
  });
  const out = useMutation({
    mutationFn: (sold: boolean) => setupApi.soldOut(dish.id, branch, sold),
    onSuccess: (_, sold) => {
      reload();
      const words = sold ? "«{name}» خلص" : "«{name}» رجع تاني";
      toast("success", branchName ? tf(`${words} في {branch}`, { name: called, branch: branchName }) : tf(words, { name: called }));
    },
    onError: (e) => toast("error", (e as Error).message),
  });
  const remove = useMutation({
    mutationFn: () => setupApi.removeDish(dish.id),
    onSuccess: () => { reload(); toast("success", tf("«{name}» اتشال من المنيو", { name: called })); onDirty(false); onClose(); },
    onError: (e) => { setRemoving(false); toast("error", (e as Error).message); },
  });
  const noPicture = useMutation({ mutationFn: () => setupApi.removePicture(dish.id), onSuccess: reload, onError: (e) => toast("error", (e as Error).message) });

  const section = menu.sections.find((s) => s.name === form.section.trim())?.id;
  const home = stations.find((s) => section && s.sections.includes(section)) ?? stations.find((s) => s.main);
  return (
    <>
      <Panel title={called} sub={dish.is_demo ? <SampleTag show /> : undefined} onBack={onClose} onSubmit={() => { if (!problems.length && !save.isPending) save.mutate(); }} foot={(
        <>
          {save.isError && <ErrorBox message={(save.error as Error).message} />}
          {branchName && <p className="text-xs text-muted-foreground">{tf("«خلص» وأماكن التجهيز هنا بتخص {branch} بس.", { branch: branchName })}</p>}
          <div className="flex gap-2">
            <Button type="button" variant="outline" className="h-11 flex-1" disabled={out.isPending} onClick={() => out.mutate(!dish.sold_out)}>{t(dish.sold_out ? "رجع تاني" : "خلص")}</Button>
            <Button type="button" variant="outline" className="h-11 flex-1" onClick={() => setRemoving(true)}>{t("شيله من المنيو")}</Button>
          </div>
          <Button type="submit" className="h-12 w-full text-base" disabled={!dirty || !!problems.length || save.isPending}>{save.isPending ? <Spinner /> : t("احفظ")}</Button>
          <StillNeeded items={problems.map(t)} />
        </>
      )}>
        <TextField label={t("الاسم")} value={form.name} onChange={(name) => set({ name })} maxLength={256} />
        {english ? (
          <div>
            <TextField label={t("الاسم بالإنجليزي (اختياري)")} dir="ltr" value={form.name_en} onChange={(name_en) => set({ name_en })} maxLength={256} />
            {enBehind(form) && <EnBehind />}
          </div>
        ) : <Button type="button" variant="ghost" className="-ms-2 -mt-4 h-11 w-fit px-2! text-primary" onClick={() => setEnglish(true)}>{t("ضيف الأسماء بالإنجليزي")}</Button>}
        <ProductPictureField id="dish-picture" current={dish.image_url} file={file} onFile={setFile} name={called} hint={t("اختيارية. بتظهر في شاشة الطلب وعلى الموقع.")} onRemove={() => noPicture.mutate()} />
        <div className="flex gap-3">
          {!form.sizes.length && <Labelled label={t("السعر")}>{(id) => <AmountInput id={id} dir="ltr" className="h-11" value={form.price} onChange={(price) => set({ price })} />}</Labelled>}
          <TextField label={t("القسم")} value={form.section} onChange={(name) => set({ section: name })} list="restaurant-sections" maxLength={128} />
        </div>
        {form.sizes.length > 0 && (
          <section className="flex flex-col gap-2">
            <h3 className="font-semibold">{t("الأحجام، وسعر كل حجم")}</h3>
            <Rows english={english} rows={form.sizes} onChange={(sizes) => set({ sizes, price: sizes.length ? form.price : form.sizes[0].price })} name={t("الحجم")} more={t("حجم كمان")} />
          </section>
        )}
        {form.groups.map((g) => {
          const on = g.id ? menu.groups.find((x) => x.id === g.id)?.dishes.length ?? 1 : 1;
          return (
            <section key={g.key} className="flex flex-col gap-2">
              <Labelled label={t("اسم المجموعة")}>{(id) => <Input id={id} dir="auto" className="h-11 font-semibold" value={g.name} maxLength={64} onChange={(e) => setGroup(g.key, { name: e.target.value })} />}</Labelled>
              {english && (
                <div>
                  <Input className="h-11 text-sm" dir="ltr" maxLength={64} aria-label={tf("{name}: الاسم بالإنجليزي", { name: g.name || t("اسم المجموعة") })} placeholder={t("الاسم بالإنجليزي (اختياري)")} value={g.name_en} onChange={(e) => setGroup(g.key, { name_en: e.target.value })} />
                  {enBehind(g) && <EnBehind />}
                </div>
              )}
              <p className="text-sm text-muted-foreground">{t(g.pick === "one" ? "لازم يختار واحد" : "يختار اللي يعجبه")}</p>
              <Rows english={english} rows={g.rows} onChange={(rows) => (rows.length ? setGroup(g.key, { rows }) : set({ groups: form.groups.filter((x) => x.key !== g.key) }))} adds
                    name={t(g.pick === "one" ? "اختيار" : "الإضافة")} more={t(g.pick === "one" ? "اختيار كمان" : "إضافة كمان")} />
              <p className="text-sm text-muted-foreground">{on > 1 ? tf("نفسها على {dishes}، وأي تعديل هيظهر فيهم كلهم", { dishes: counts.dishes(on) }) : t("على الصنف ده بس")}</p>
              {g.id && !changed && <Button type="button" variant="ghost" className="h-11 w-fit px-2 text-primary" onClick={() => setSharing(g)}>{t("حطها على أصناف تانية")}</Button>}
            </section>
          );
        })}
        <div className="flex flex-wrap gap-2">
          {!form.sizes.length && <Button type="button" variant="outline" className="h-11" onClick={() => set({ sizes: [row(t("صغير"), form.price), row(t("كبير"), "")] })}><Plus className="size-4" />{t("أحجام")}</Button>}
          <Button type="button" variant="outline" className="h-11" onClick={() => set({ groups: [...form.groups, newGroup("any", t("إضافات"))] })}><Plus className="size-4" />{t("إضافات")}</Button>
          <Button type="button" variant="outline" className="h-11" onClick={() => set({ groups: [...form.groups, newGroup("one", t("اختيار"))] })}><Plus className="size-4" />{t("اختيار، زي السكر")}</Button>
        </div>
        {several && !form.ready && home && (
          <Labelled label={t("بيتجهز في")}>{(id) => (
            <Select id={id} className="h-11" value={form.station === home.id ? "" : form.station} onChange={(e) => set({ station: e.target.value })}>
              <option value="">{tf("{station}، زي باقي القسم", { station: home.name })}</option>
              {stations.filter((s) => s.id !== home.id).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </Select>
          )}</Labelled>
        )}
        <Tick checked={form.ready} onChange={(ready) => set({ ready })} title={t("بيتشترى جاهز")} note={t("زي المياه والكانز. بيتعد في المخزن.")} />
      </Panel>
      {sharing?.id && <ShareDialog group={{ id: sharing.id, name: sharing.name }} menu={menu} onClose={() => setSharing(null)}
                                   onDone={(on) => {
                                     setSharing(null);
                                     reload();
                                     if (!on.has(dish.id)) setForm((f) => ({ ...f, groups: f.groups.filter((g) => g.id !== sharing.id) }));
                                     toast("success", tf("«{name}» بقت على {dishes}", { name: sharing.name, dishes: counts.dishes(on.size) }));
                                   }} />}
      <ConfirmDialog open={removing} onClose={() => setRemoving(false)} onConfirm={() => remove.mutate()} title={tf("تشيل «{name}» من المنيو؟", { name: called })}
                     message={t("هيختفي من شاشة الطلب في كل الفروع. الفواتير القديمة مش هتتغير.")} confirmLabel={t("شيله من المنيو")} />
    </>
  );
}
