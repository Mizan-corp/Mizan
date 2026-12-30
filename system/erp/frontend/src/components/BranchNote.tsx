// What a user limited to some branches is told. «بتشوف فرع … بس»: once above a list that holds every branch's
// records, so a missing invoice isn't taken for a lost one. «… وانت مش مضاف عليه»: on a record they see (one of
// several branches, not all theirs) and can't change, as its form opens, not after they fill it.
import { useQuery } from "@tanstack/react-query";
import { MapPin } from "lucide-react";
import { REMEMBERED, remembered } from "@app/lib/connection";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { useAuth } from "@/stores/auth";

/** `seen`: the lists hold this branch's records for the user; `mine`: they work there, so they change them
 * (platform/permissions/branches.py). Missing in an answer remembered from before it was sent. */
interface Place { id: string; name: string; seen?: boolean; mine?: boolean }

const ONE = "بتشوف {branch} بس";
const TWO = "بتشوف {branch} و{other} بس";
const FEW = "بتشوف {n} فروع بس: {names}";
const MANY = "بتشوف {n} فرع بس: {names}";

addErpStrings({
  [ONE]: "You see only {branch}",
  [TWO]: "You see only {branch} and {other}",
  [FEW]: "You see only {n} branches: {names}",
  [MANY]: "You see only {n} branches: {names}",
  "، ": ", ",
  "{what} على {place}، وانت مش مضاف عليه. اطلب من المدير يضيفك.": "{what} belongs to {place}, and you aren't added to it. Ask your manager to add you.",
  "{what} على {place}، وانت مش مضاف عليهم. اطلب من المدير يضيفك.": "{what} belongs to {place}, and you aren't added to them. Ask your manager to add you.",
  "انت مش مضاف على {place}. اطلب من المدير يضيفك.": "You aren't added to {place}. Ask your manager to add you.",
});

/** «فرع المعادي», but «المخزن الرئيسي» and «معرض الهرم» as they are. */
export const called = (name: string) => (/^(ال)?(فرع|مخزن|معرض|محل)(\s|$)/.test(name) || !/[\u0600-\u06ff]/.test(name) ? name : `فرع ${name}`);

export const usePlaces = () => useQuery<Place[]>({
  queryKey: ["warehouses"], queryFn: () => remembered<Place[]>("/stock/warehouses"), staleTime: 5 * 60_000, ...REMEMBERED,
}).data;

/** The branches somebody names on what they add, and whether it may be the whole company's, of no branch. */
export function useOwnBranches() {
  const places = usePlaces() ?? [], company = useAuth((s) => s.user?.all_branches !== false);
  return { company, mine: company ? places : places.filter((b) => b.mine !== false) };
}

/** Why the user can't change a record of these branches, in the server's words (must_work_in there), or
 * null when they can. `what`: «المصروف ده», a key of the page's own strings; empty when they are choosing
 * the branch. */
export function useAway() {
  const places = usePlaces();
  const { t, tf, en } = useErpText();
  return (what: string, ...ids: (string | null | undefined)[]) => {
    const away = (places ?? []).filter((b) => b.mine === false && ids.includes(b.id)).map((b) => (en ? `\u2068${b.name}\u2069` : called(b.name)));
    if (!away.length) return null;
    const place = away.join(en ? " and " : " و");
    if (!what) return tf("انت مش مضاف على {place}. اطلب من المدير يضيفك.", { place });
    return tf(away.length > 1 ? "{what} على {place}، وانت مش مضاف عليهم. اطلب من المدير يضيفك." : "{what} على {place}، وانت مش مضاف عليه. اطلب من المدير يضيفك.", { what: t(what), place });
  };
}

export function AwayNote({ what = "", branches }: { what?: string; branches: (string | null | undefined)[] }) {
  const said = useAway()(what, ...branches);
  return said && <p role="status" className="rounded-xl border border-warning/40 bg-warning/10 p-3 text-xs">{said}</p>;
}

export function BranchNote() {
  const { t, tf, en } = useErpText();
  const data = usePlaces();
  const seen = (data ?? []).filter((b) => b.seen).map((b) => (en ? b.name : called(b.name)));
  if (!data || !seen.length || data.every((b) => b.seen !== false)) return null;
  const said = seen.length === 1 ? tf(ONE, { branch: seen[0] })
    : seen.length === 2 ? tf(TWO, { branch: seen[0], other: seen[1] })
      : tf(seen.length <= 10 ? FEW : MANY, { n: seen.length, names: seen.join(t("، ")) });
  return (
    <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
      <MapPin className="size-3.5 shrink-0" aria-hidden />
      <span dir="auto">{said}</span>
    </p>
  );
}
