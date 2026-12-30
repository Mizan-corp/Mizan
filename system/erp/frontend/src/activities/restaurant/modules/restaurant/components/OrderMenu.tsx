// The menu a waiter writes from: by section or by name, one press adds, a dish with sizes asks.
import { type ReactNode, useState } from "react";
import { Plus, Search } from "lucide-react";
import { Input } from "@/components/ui";
import { cn } from "@/lib/utils";
import { useErpText } from "@app/lib/erpStrings";
import { DISH_WORDS } from "../restaurantStrings";
import type { Draft } from "../draft";
import type { Dish, Menu } from "../setupApi";
import { plain, QtyStep, Tab, Tabs } from "./orderParts";

const TOP = "top";
const REST = "rest";

function Row({ dish, asks, draft, onAdd, onStep }: { dish: Dish; asks: boolean; draft: Draft; onAdd: () => void; onStep: (line: string, by: number) => void }) {
  const { t, tf, named } = useErpText();
  const name = named(dish.name, dish.name_en);
  const mine = draft.lines.filter((x) => x.product_id === dish.id);
  const count = mine.reduce((n, x) => n + x.qty, 0);
  const off = dish.sold_out ? t("خلص") : dish.price == null ? t("من غير سعر") : null;
  const plus = "flex h-11 shrink-0 items-center justify-center gap-2 rounded-lg border border-input bg-card text-primary outline-none hover:border-primary focus-visible:ring-[3px] focus-visible:ring-ring/40";
  return (
    <li className={cn("flex min-h-19 items-center gap-2 border-b border-border/70 pe-3 lg:min-h-24 lg:border-e", count > 0 && "bg-primary/6")}>
      <button type="button" disabled={!!off} onClick={onAdd} className="min-w-0 flex-1 self-stretch px-4 py-2.5 text-start outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40 focus-visible:ring-inset enabled:hover:bg-accent/50">
        <strong className={cn("block font-semibold wrap-break-word", off && "text-muted-foreground", dish.sold_out && "line-through")}><bdi>{name}</bdi></strong>
        {off ? <span className={cn("block text-sm", dish.sold_out && "font-medium text-destructive-ink")}>{off}</span>
          : <span className="block font-bold tabular-nums">{dish.sizes.length > 0 ? tf("من {price}", { price: plain(dish.price!) }) : plain(dish.price!)}</span>}
      </button>
      {!off && (count > 0 && !asks && mine.length === 1 && !mine[0].tried ? <QtyStep tight value={count} name={name} onStep={(by) => onStep(mine[0].id, by)} />
        : <button type="button" aria-label={count ? tf("ضيف {name} تاني", { name }) : tf("ضيف {name}", { name })} onClick={onAdd} className={cn(plus, count ? "px-3" : "w-11")}>
            {count > 0 && <b className="num text-foreground">{count}</b>}<Plus className="size-5" aria-hidden />
          </button>)}
    </li>
  );
}

export function OrderMenu({ menu, draft, head, onAdd, onStep }: {
  menu: Menu; draft: Draft; head: ReactNode; onAdd: (dish: Dish) => void; onStep: (line: string, by: number) => void;
}) {
  const { t, named } = useErpText(DISH_WORDS);
  const [find, setFind] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const want = find.trim().toLowerCase();
  const top = menu.top.map((id) => menu.dishes.find((d) => d.id === id)).filter((d): d is Dish => !!d);
  // Sections in the order their first dish was written.
  const sections = [...new Set(menu.dishes.map((d) => d.section_id))].map((id) => ({ id: id ?? REST, section: menu.sections.find((s) => s.id === id) }));
  // «الأكثر طلبًا» once it says something the sections don't.
  const at = picked ?? (top.length >= 6 ? TOP : sections[0]?.id);
  const shown = want ? menu.dishes.filter((d) => d.name.toLowerCase().includes(want) || d.name_en?.toLowerCase().includes(want))
    : at === TOP ? top : menu.dishes.filter((d) => (d.section_id ?? REST) === at);
  const tab = (id: string, name: string) => <Tab key={id} on={!want && at === id} onPick={() => { setPicked(id); setFind(""); }}>{name}</Tab>;
  const asks = (d: Dish) => d.sizes.length > 0 || d.groups.some((id) => menu.groups.some((g) => g.id === id && g.choices.length > 0));
  return (
    <section aria-label={t("المنيو")} className="flex min-w-0 flex-col bg-card max-lg:flex-1 lg:h-[calc(100dvh-7.5rem)] lg:overflow-hidden lg:rounded-xl lg:border lg:border-border">
      <div className="z-10 flex flex-col gap-2 border-b border-border bg-card p-3 max-lg:sticky max-lg:top-14">
        <div className="flex items-center gap-2">
          {head}
          <div className="relative min-w-0 flex-1">
            <Search aria-hidden className="pointer-events-none absolute start-3 top-3 size-5 text-muted-foreground" />
            <Input type="search" className="h-11 ps-10" placeholder={t("دوّر على صنف")} aria-label={t("دوّر على صنف")} value={find} onChange={(e) => setFind(e.target.value)} />
          </div>
        </div>
        {(sections.length > 1 || top.length >= 6) && <Tabs label={t("الأقسام")}>{top.length >= 6 && tab(TOP, t("الأكثر طلبًا"))}{sections.map(({ id, section }) => tab(id, section ? named(section.name, section.name_en) : t("من غير قسم")))}</Tabs>}
      </div>
      <ul className="grid content-start lg:flex-1 lg:grid-cols-3 lg:overflow-y-auto">
        {shown.map((d) => <Row key={d.id} dish={d} asks={asks(d)} draft={draft} onAdd={() => onAdd(d)} onStep={onStep} />)}
        {!shown.length && <li className="col-span-full py-10 text-center text-muted-foreground">{want ? t("مفيش صنف بالاسم ده.") : t("المنيو لسه فاضي.")}</li>}
      </ul>
    </section>
  );
}
