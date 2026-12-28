// «بتشوف فرع … بس»: said once above a list that holds every branch's records, to who sees only some of
// them, so a missing invoice isn't taken for a lost one.
import { useQuery } from "@tanstack/react-query";
import { MapPin } from "lucide-react";
import { REMEMBERED, remembered } from "@app/lib/connection";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";

/** `seen`: the lists hold this branch's records for the user (platform/permissions/branches.py).
 * Missing in an answer remembered from before it was sent. */
interface Place { id: string; name: string; seen?: boolean }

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
});

/** «فرع المعادي», but «المخزن الرئيسي» and «معرض الهرم» as they are. */
const called = (name: string) => (/^(ال)?(فرع|مخزن|معرض|محل)(\s|$)/.test(name) || !/[\u0600-\u06ff]/.test(name) ? name : `فرع ${name}`);

export function BranchNote() {
  const { t, tf, en } = useErpText();
  const { data } = useQuery<Place[]>({
    queryKey: ["warehouses"], queryFn: () => remembered<Place[]>("/stock/warehouses"), staleTime: 5 * 60_000, ...REMEMBERED,
  });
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
