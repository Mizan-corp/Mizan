import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, Search } from "lucide-react";
import { Badge, Button, ConfirmDialog, ErrorBox, Input, Spinner, useToast } from "@/components/ui";
import { ApiError, apiUrl } from "@/lib/api";
import { readAmount } from "@/lib/format";
import { cn } from "@/lib/utils";
import { AmountInput } from "@app/components/AmountInput";
import { SampleTag } from "@app/components/SampleTag";
import { amountProblem } from "@app/lib/amount";
import { useErpText } from "@app/lib/erpStrings";
import { DISH_WORDS } from "../restaurantStrings";
import { imageSrc } from "@activities/general/modules/inventory/lib";
import { type Dish, type Menu, setupApi } from "../setupApi";
import { Labelled, plain, TextField, useCounts } from "./setupParts";

/** One line of the menu: name, price, section. Enter saves it and is ready for the next. */
function WriteLine({ menu }: { menu: Menu }) {
  const { t, tf, en } = useErpText(DISH_WORDS);
  const qc = useQueryClient();
  const first = useRef<HTMLInputElement>(null);
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const [section, setSection] = useState("");
  const [twice, setTwice] = useState(false);
  const add = useMutation({
    mutationFn: (again: boolean) => setupApi.addDish({ name: name.trim(), price: readAmount(price, 2)?.toFixed(2) ?? null, section: section.trim() || null, again }),
    onSuccess: () => {
      setName("");
      setPrice("");
      setTwice(false);
      first.current?.focus();
      return qc.invalidateQueries({ queryKey: ["restaurant"] });
    },
    onError: (e) => setTwice(e instanceof ApiError && e.status === 409),
  });
  const ready = !!name.trim() && !amountProblem(price) && !add.isPending;
  const empty = !menu.dishes.length;
  return (
    <>
      <form className="border-b border-border p-3 lg:p-4" onSubmit={(e) => { e.preventDefault(); if (ready) add.mutate(false); }}>
        <div className="grid grid-cols-[6.5rem_minmax(0,1fr)_auto] items-start gap-2 lg:grid-cols-[minmax(0,1fr)_8rem_12rem_auto] lg:gap-3">
          <div className="col-span-full lg:col-span-1"><TextField ref={first} label={t("الصنف")} value={name} onChange={setName} maxLength={256} placeholder={empty ? t("مثلًا: كشري") : undefined} /></div>
          <Labelled label={t("السعر")}>{(id) => <AmountInput id={id} dir="ltr" className="h-11" value={price} onChange={setPrice} />}</Labelled>
          <TextField label={t("القسم")} value={section} onChange={setSection} list="restaurant-sections" maxLength={128} placeholder={empty ? t("مثلًا: أطباق") : undefined} />
          <Button type="submit" variant="outline" className="mt-[1.625rem] h-11" disabled={!ready}>{add.isPending ? <Spinner /> : <Plus className="size-4" />}{t("ضيف")}</Button>
        </div>
        {add.isError && !twice && <div className="mt-3"><ErrorBox message={(add.error as Error).message} /></div>}
        <datalist id="restaurant-sections">{menu.sections.map((s) => <option key={s.id} value={s.name}>{en && s.name_en ? s.name_en : undefined}</option>)}</datalist>
      </form>
      <ConfirmDialog open={twice} danger={false} onClose={() => setTwice(false)} onConfirm={() => add.mutate(true)} title={t("تضيفه تاني؟")}
                     message={tf("«{name}» مكتوب في المنيو قبل كده.", { name: name.trim() })} confirmLabel={t("ضيفه تاني")} />
    </>
  );
}

function DishRow({ dish, menu, picked, onPick }: { dish: Dish; menu: Menu; picked: boolean; onPick: () => void }) {
  const { t, tf, named, lang } = useErpText();
  const counts = useCounts();
  const name = named(dish.name, dish.name_en);
  const has = [dish.sizes.length > 0 && counts.sizes(dish.sizes.length), ...dish.groups.map((id) => menu.groups.find((g) => g.id === id)).map((g) => g && named(g.name, g.name_en)), !dish.made_here && t("بيتشترى جاهز")].filter(Boolean).join(" · ");
  const picture = imageSrc(dish.image_url, apiUrl);
  return (
    <li>
      <button type="button" aria-pressed={picked} onClick={onPick}
              className={cn("flex min-h-14 w-full items-center gap-3 rounded-lg px-3 py-2 text-start outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/40", picked && "bg-primary/8 ring-2 ring-primary")}>
        {picture && <img src={picture} alt="" loading="lazy" className="size-10 shrink-0 rounded-md object-cover" />}
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-2"><strong className="min-w-0 font-semibold wrap-break-word" lang={lang(name)} dir="auto">{name}</strong><SampleTag show={dish.is_demo} /></span>
          {has && <span className="block text-sm text-muted-foreground">{has}</span>}
        </span>
        {dish.sold_out && <Badge tone="danger">{t("خلص")}</Badge>}
        {dish.price == null ? <Badge tone="warning">{t("من غير سعر")}</Badge>
          : <span className={cn("shrink-0 font-semibold tabular-nums", dish.sold_out && "text-muted-foreground")}>{dish.sizes.length ? tf("من {price}", { price: plain(dish.price) }) : plain(dish.price)}</span>}
      </button>
    </li>
  );
}

export function MenuTab({ menu, picked, onPick }: { menu: Menu; picked: string | null; onPick: (id: string) => void }) {
  const { t, named } = useErpText(DISH_WORDS);
  const { toast } = useToast();
  const qc = useQueryClient();
  const [find, setFind] = useState("");
  const example = useMutation({
    mutationFn: setupApi.example,
    onSuccess: () => { toast("success", t("المنيو المثال اتحط. عدّل فيه، أو شيله من شريط البيانات التجريبية.")); return qc.invalidateQueries(); },
    onError: (e) => toast("error", (e as Error).message),
  });
  const want = find.trim().toLowerCase();
  const shown = want ? menu.dishes.filter((d) => d.name.toLowerCase().includes(want) || d.name_en?.toLowerCase().includes(want)) : menu.dishes;
  // Sections in the order their first dish was written.
  const order = [...new Set(menu.dishes.map((d) => d.section_id))].map((id) => ({ id, section: menu.sections.find((s) => s.id === id) }));
  return (
    <>
      <WriteLine menu={menu} />
      {!menu.dishes.length ? (
        <div className="flex flex-col items-center gap-2 px-4 py-16 text-center">
          <h2 className="text-xl font-semibold">{t("اكتب أول صنف وسعره")}</h2>
          <p className="text-muted-foreground">{t("أو ابدأ من منيو مثال، وعدّلها بعدين.")}</p>
          <Button type="button" variant="outline" className="mt-3 h-11" disabled={example.isPending} onClick={() => example.mutate()}>{example.isPending && <Spinner />}{t("ابدأ بمنيو مثال")}</Button>
        </div>
      ) : (
        <div className="flex flex-col gap-4 p-3 lg:p-4">
          {menu.dishes.length > 8 && (
            <div className="relative">
              <Search aria-hidden className="pointer-events-none absolute start-3 top-3 size-5 text-muted-foreground" />
              <Input type="search" className="h-11 ps-10" placeholder={t("دوّر على صنف")} aria-label={t("دوّر على صنف")} value={find} onChange={(e) => setFind(e.target.value)} />
            </div>
          )}
          {order.map(({ id, section }) => {
            const dishes = shown.filter((d) => d.section_id === id);
            const name = section ? named(section.name, section.name_en) : t("من غير قسم");
            return dishes.length > 0 && (
              <section key={id ?? "none"} aria-label={name}>
                <h2 className="px-3 pb-1 text-sm font-semibold text-muted-foreground"><bdi>{name}</bdi></h2>
                <ul className="divide-y divide-border/60">{dishes.map((d) => <DishRow key={d.id} dish={d} menu={menu} picked={picked === d.id} onPick={() => onPick(d.id)} />)}</ul>
              </section>
            );
          })}
          {!shown.length && <p className="py-8 text-center text-muted-foreground">{t("مفيش صنف بالاسم ده.")}</p>}
        </div>
      )}
    </>
  );
}
