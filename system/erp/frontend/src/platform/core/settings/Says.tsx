import { Minus, Plus } from "lucide-react";
import { useErpText } from "@app/lib/erpStrings";
import { firstName } from "./parts";
import type { Shop } from "./Staff";
import { changes, everywhere, opened, type Person, type Role, told, type Work } from "./work";

const MOST = 8;

/** What saving will change for someone, before it's saved: what they gain, what they lose, and where. */
export function Says({ person, shop, now, next }: { person: Person; shop: Shop; now: Work; next: Work }) {
  const { t, tf, named } = useErpText();
  const diff = changes(now, next);
  const join = (names: string[]) => {
    const rest = names.length > MOST + 1 ? names.length - MOST : 0; // never "and 1 more"
    return names.slice(0, rest ? MOST : undefined).join(t("، ")) + (rest ? ` ${tf("و{n} كمان", { n: rest })}` : "");
  };
  const all = everywhere(next, shop.permissions), was = everywhere(now, shop.permissions), widens = all && !was, narrows = !all && was;
  const role = (id: string | null, every = true) => {
    const r: Role | undefined = shop.roles.find((x) => x.id === id), as = r && told(r, every);
    return as ? named(as.name, as.name_en) : t("من غير دور");
  };
  // What a part that is off asks for changes nothing they can do today.
  const names = (ids: string[]) => shop.permissions.filter((p) => p.installed && ids.includes(p.id)).map((p) => named(p.name, p.name_en));
  const asleep = [...diff.gains, ...diff.loses].filter((id) => shop.permissions.some((p) => p.id === id && !p.installed)).length;
  const branches = shop.branches.filter((b) => next.warehouse_ids.includes(b.id)).map((b) => `\u2068${b.name}\u2069`);
  const title = shop.titles.find((x) => x.id === next.position_id);
  // What is the whole company's opens with «كل الفروع» and closes with it, though it is in their role all along.
  const had = opened(now, shop.permissions), has = opened(next, shop.permissions);
  const gains = names(has.filter((p) => !had.includes(p))), loses = names(had.filter((p) => !has.includes(p)));
  if (widens && next.permissions.includes("finance")) gains.unshift(t("حسابات الشركة"));
  if (narrows && now.permissions.includes("finance")) loses.unshift(t("حسابات الشركة"));
  if (diff.manager) (next.is_manager ? gains : loses).push(t("شغل المدير"));

  const lines = [
    widens ? t("الفروع: كل الفروع، وأي فرع يتفتح بعد كده") : (diff.branches || narrows) && (branches.length ? tf("الفروع: {names}", { names: join(branches) }) : all ? t("الفروع: من غير فرع متحدد") : t("من غير فرع: مش هيقدر يبيع ولا يفتح وردية")),
    diff.every && all === was && t(next.all_branches ? "«كل الفروع» لما يشتغل بدور بيدير" : "«كل الفروع» مش هتبقى معاه"),
    diff.others && (next.other_role_ids.length ? tf("أدواره التانية: {names}", { names: join(next.other_role_ids.map((id) => role(id, next.all_branches || next.one_place))) }) : t("مش هيبقى له أدوار تانية")),
    diff.position && (title ? tf("المسمى: {name}", { name: named(title.name, title.name_en) }) : t("من غير مسمى وظيفي")),
    asleep > 0 && tf("صلاحيات لحاجات مش شغالة في محلك: {n}", { n: asleep }),
  ].filter((x): x is string => !!x);
  return (
    <div className="space-y-1.5 leading-relaxed">
      <p className="font-medium">{tf("اللي هيتغيّر عند {name}، على طول وعلى كل الأجهزة:", { name: `\u2068${firstName(person)}\u2069` })}</p>
      <ul role="list" className="space-y-1">
        {diff.role && <li className="ps-5.5">{tf("الدور: من {from} لـ{to}", { from: role(now.role_id, was), to: role(next.role_id, all) })}</li>}
        {gains.length > 0 && <li className="flex items-start gap-2"><Plus className="mt-1 size-3.5 shrink-0 text-success-ink" aria-hidden /><span><b className="font-medium">{t("هيزيد:")}</b> {join(gains)}</span></li>}
        {loses.length > 0 && <li className="flex items-start gap-2"><Minus className="mt-1 size-3.5 shrink-0 text-destructive-ink" aria-hidden /><span><b className="font-medium">{t("هيتشال:")}</b> {join(loses)}</span></li>}
        {lines.map((line) => <li key={line} className="ps-5.5">{line}</li>)}
      </ul>
    </div>
  );
}
