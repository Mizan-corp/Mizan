// A dish that asks: its size, what goes on it, and a note for the kitchen.
import { useState } from "react";
import { Minus, Plus } from "lucide-react";
import { Input, Modal } from "@/components/ui";
import { cn } from "@/lib/utils";
import { D } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import { groupsOf, type Picks, priceOf } from "../draft";
import type { Dish, Group } from "../setupApi";
import { filled, mainButton, plain } from "./orderParts";
import { ORDER_WORDS } from "../orderStrings";

const choice = (on: boolean) => cn("min-h-14 rounded-lg border-2 px-3 py-2 font-medium outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40",
  on ? "border-primary bg-primary/8 text-primary" : "border-input hover:border-primary/50");

export function OptionsSheet({ dish, groups, onAdd, onClose }: { dish: Dish; groups: Group[]; onAdd: (picks: Picks) => void; onClose: () => void }) {
  const { t, tf, named } = useErpText(ORDER_WORDS);
  const [picks, setPicks] = useState<Picks>({ size: null, options: [], note: "", qty: 1 });
  const asked = groupsOf(dish, groups);
  const open = asked.find((g) => g.pick === "one" && !g.choices.some((c) => picks.options.includes(c.id)));
  const missing = dish.sizes.length && !picks.size ? t("الحجم") : open && named(open.name, open.name_en);
  const toggle = (g: Group, id: string) => setPicks((p) => {
    const others = g.pick === "one" ? p.options.filter((o) => !g.choices.some((c) => c.id === o)) : p.options;
    return { ...p, options: g.pick === "any" && others.includes(id) ? others.filter((o) => o !== id) : [...others, id] };
  });
  const price = D(priceOf(dish, groups, picks)).times(picks.qty).toFixed(2);
  const side = "grid size-14 place-items-center text-primary disabled:text-muted-foreground/40";
  return (
    <Modal open onClose={onClose} title={named(dish.name, dish.name_en)}>
      <div className="flex flex-col gap-5">
        {dish.sizes.length > 0 && (
          <div role="radiogroup" aria-label={t("الحجم")}>
            <h3 className="mb-2 font-semibold">{t("الحجم")}</h3>
            <div className="grid grid-cols-3 gap-2">
              {dish.sizes.map((s) => (
                <button key={s.id} type="button" role="radio" aria-checked={picks.size === s.id} className={cn(choice(picks.size === s.id), "text-center")} onClick={() => setPicks((p) => ({ ...p, size: s.id }))}>
                  <span className="block wrap-break-word"><bdi>{named(s.name, s.name_en)}</bdi></span><span className="block font-bold tabular-nums">{plain(s.price)}</span>
                </button>
              ))}
            </div>
          </div>
        )}
        {asked.map((g) => (
          <div key={g.id} role={g.pick === "one" ? "radiogroup" : "group"} aria-label={named(g.name, g.name_en)}>
            <h3 className="mb-2 font-semibold"><bdi>{named(g.name, g.name_en)}</bdi></h3>
            <div className={g.pick === "one" ? "grid grid-cols-3 gap-2" : "grid gap-2"}>
              {g.choices.map((c) => {
                const on = picks.options.includes(c.id);
                return (
                  <button key={c.id} type="button" {...(g.pick === "one" ? { role: "radio", "aria-checked": on } : { "aria-pressed": on })} onClick={() => toggle(g, c.id)}
                          className={cn(choice(on), g.pick === "one" ? "text-center" : "flex items-center justify-between gap-3 text-start")}>
                    <span className="min-w-0 wrap-break-word"><bdi>{named(c.name, c.name_en)}</bdi></span>
                    {D(c.price).gt(0) && <bdi dir="ltr" className="num font-bold">+{plain(c.price)}</bdi>}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
        <label className="flex flex-col gap-2">
          <span className="font-semibold">{t("ملاحظة للمطبخ")}</span>
          <Input dir="auto" className="h-12" maxLength={200} value={picks.note} placeholder={t("مثلًا: من غير شطة")} onChange={(e) => setPicks((p) => ({ ...p, note: e.target.value }))} />
        </label>
      </div>
      <div className="sticky -bottom-4 -mx-5 mt-5 -mb-4 flex gap-3 border-t border-border bg-card px-5 py-3">
        <div role="group" aria-label={t("العدد")} className="flex shrink-0 items-center rounded-xl border border-input">
          <button type="button" className={side} aria-label={t("قلّل")} disabled={picks.qty === 1} onClick={() => setPicks((p) => ({ ...p, qty: p.qty - 1 }))}><Minus className="size-5" /></button>
          <output className="num min-w-7 text-center text-lg font-bold">{picks.qty}</output>
          <button type="button" className={side} aria-label={t("زوّد")} disabled={picks.qty === 99} onClick={() => setPicks((p) => ({ ...p, qty: p.qty + 1 }))}><Plus className="size-5" /></button>
        </div>
        <button type="button" className={cn(mainButton, !missing && filled)} disabled={!!missing} onClick={() => onAdd(picks)}>
          {missing ? tf("اختار {what}", { what: missing }) : <><span>{t("ضيف")}</span><b className="ms-auto text-2xl"><span className="num">{plain(price)}</span></b></>}
        </button>
      </div>
    </Modal>
  );
}
