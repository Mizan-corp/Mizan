import { ChevronDown } from "lucide-react";
import { useId, useState } from "react";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { Switch } from "@/components/kit/switch";
import { SWITCH } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import { firstName, HELP, managerSays, PANEL, ROW } from "./parts";
import type { Shop } from "./Staff";
import { type Draft, flip, opened, type Permission, type Person, type Role, type Work } from "./work";

/** What someone may do, by area, over their role: what was added to it and what was taken off is said beside
 * each. `limits`: what others ask about a role, when they have one of their own. */
export function Rights({ person, shop, now, next, draft, role, locked, limits, onDraft }: {
  person: Person; shop: Shop; now: Work; next: Work; draft: Draft; role?: Role; locked: boolean; limits?: React.ReactNode; onDraft: (draft: Draft) => void;
}) {
  const { t, tf, named, en } = useErpText();
  const can = useAuth((s) => s.can);
  const id = useId();
  const has = (p: Permission) => next.permissions.includes(p.id), ofRole = (p: Permission) => !!role?.grants.includes(p.id);
  // On in their role, and shut until they have «كل الفروع»: shown pale, and not counted among what they may do.
  const works = opened(next, shop.permissions), waits = (p: Permission) => has(p) && !works.includes(p.id);
  const here = shop.permissions.filter((p) => p.installed);
  const areas = [...new Map(here.map((p) => [p.area.id, p.area])).values()].map((a) => ({ ...a, items: here.filter((p) => p.area.id === a.id) }));
  // Held though the part that asks for it is off: it works again the day that part does, so it is never out of sight.
  const off = shop.permissions.filter((p) => !p.installed && (now.permissions.includes(p.id) || has(p)));
  const differs = !!role && [...here, ...off].some((p) => has(p) !== ofRole(p));

  const line = (p: Permission) => {
    const on = has(p), name = named(p.name, p.name_en), about = p.about && named(p.about, p.about_en);
    // Nobody gives what their own role doesn't have, but what was there before can be put back.
    const beyond = !on && !now.permissions.includes(p.id) && !p.may_give;
    const says = beyond && !locked ? t("مش مع دورك إنت") : waits(p) ? t("محتاجة «كل الفروع»") : role && on !== ofRole(p) ? t(on ? "زيادة عن الدور" : "اتشالت من الدور") : "";
    const key = `${id}-${p.id}`;
    return (
      <li key={p.id} className="flex min-h-11 items-center justify-between gap-5 px-4 py-1.5 sm:px-5 md:min-h-10">
        <span className="min-w-0">
          <span id={key}>{name}</span>
          {p.is_new && <span id={`${key}-new`} className="ms-1.5 text-xs font-semibold text-primary">{t("جديدة")}</span>}
          {about && <span id={`${key}-about`} className={cn("block", HELP)}>{about}</span>}
          {says && <span id={`${key}-says`} className={cn("block text-[13px]", beyond || waits(p) ? "text-muted-foreground" : "text-primary")}>{says}</span>}
        </span>
        <Switch aria-labelledby={key} aria-describedby={[p.is_new && `${key}-new`, about && `${key}-about`, says && `${key}-says`].filter(Boolean).join(" ") || undefined} checked={on} disabled={locked || beyond} className={cn(SWITCH, waits(p) && "opacity-45")}
          onCheckedChange={(want) => onDraft(flip(now, draft, shop.roles, p.id, want))} />
      </li>
    );
  };

  return (
    <section className={PANEL} aria-labelledby={`${id}-title`}>
      <div className="flex items-baseline justify-between gap-4 px-4 pt-3.5 pb-2.5 sm:px-5">
        <h2 id={`${id}-title`} className="min-w-0 text-base font-semibold">{tf("{name}: مسموح بإيه", { name: `\u2068${firstName(person)}\u2069` })}</h2>
        {differs && <span className="shrink-0 text-[13px] text-muted-foreground">{t("غير الدور الأصلي")}</span>}
      </div>
      {areas.map((a) => {
        const on = a.items.filter((p) => has(p) && !waits(p)).length;
        return (
          <Area key={a.id} name={en ? a.name_en : a.name} count={on === a.items.length ? t("الكل") : on ? tf("{n} من {all}", { n: on, all: a.items.length }) : t("مفيش")}
            touched={a.items.some((p) => p.id in draft.flips)}>{a.items.map(line)}</Area>
        );
      })}
      {off.length > 0 && (
        <Area name={t("حاجات مش شغالة في محلك")} count={String(off.filter(has).length)} touched={off.some((p) => p.id in draft.flips)}
          help={t("مسموح له بيها، ومالهاش أثر دلوقتي. أول ما تتشغّل هيقدر يعملها.")}>{off.map(line)}</Area>
      )}
      <div className={cn(ROW, "flex items-center justify-between gap-5")}>
        <div className="min-w-0"><p id={`${id}-manager`} className="font-medium">{t("مدير")}</p><p id={`${id}-manager-says`} className={HELP}>{t(managerSays(next.permissions))}</p></div>
        <Switch aria-labelledby={`${id}-manager`} aria-describedby={`${id}-manager-says`} checked={next.is_manager} className={SWITCH}
          disabled={locked || (!next.is_manager && !now.is_manager && !can("supervise"))}
          onCheckedChange={(manager) => onDraft({ ...draft, manager })} />
      </div>
      {limits && <div className={cn(ROW, "empty:hidden")}>{limits}</div>}
    </section>
  );
}

/** One area, folded to its name and how much of it is allowed. It opens by itself once something in it changes. */
function Area({ name, count, help, touched, children }: { name: string; count: string; help?: string; touched: boolean; children: React.ReactNode }) {
  const id = useId();
  const { lang } = useErpText();
  const [open, setOpen] = useState(touched);
  return (
    <div className="border-t border-border text-sm">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}
        className="flex min-h-12 w-full items-center gap-3 px-4 text-start transition-colors hover:bg-secondary/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring sm:px-5 md:min-h-11">
        <span className="min-w-0 flex-1 font-medium" lang={lang(name)}>{name}</span>
        <span className="shrink-0 text-[13px] text-muted-foreground tabular-nums">{count}</span>
        <ChevronDown className={cn("size-4 shrink-0 text-muted-foreground transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      {open && <div id={id} className="pb-2.5">{help && <p className={cn(HELP, "px-4 pb-1 sm:px-5")}>{help}</p>}<ul role="list">{children}</ul></div>}
    </div>
  );
}
