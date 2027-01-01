/** Where this person starts what their business does all day: the till, or what stands in its place (a restaurant's orders). */
import { type LucideIcon, ShoppingCart } from "lucide-react";
import { useAuth } from "@/stores/auth";
import { homeStart } from "@app/framework/registry";
import { useRoleScreens } from "@app/lib/nav";

export interface Start { to: string; label: string; label_en: string; icon: LucideIcon; sells: boolean; screen: string }
const TILL: Start = { to: "/pos", label: "نقطة البيع", label_en: "Point of sale", icon: ShoppingCart, sells: true, screen: "pos.pos" };

/** What the person can start, with the place they sell from first. */
export function useStarts(branch?: string | null): Start[] {
  const { data } = useRoleScreens();
  const can = useAuth((s) => s.can);
  const on = (feature: string) => {
    const places = data?.features?.[feature];
    return Array.isArray(places) ? (branch ? places.includes(branch) : places.length > 0) : places === true;
  };
  const found = (data?.screens ?? []).flatMap((s): Start[] => {
    if (s.path === TILL.to) return [TILL];
    const start = homeStart(s.id);
    if (!start || !can(start.perm)) return [];
    const { label, label_en, to } = start.without && !on(start.without.feature) ? start.without : start;
    return [{ label, label_en, to, icon: start.icon, sells: !!start.sells, screen: s.id }];
  });
  return [...found.filter((s) => s.sells), ...found.filter((s) => !s.sells)];
}

/** Where they sell; nothing for who doesn't. */
export const useSelling = (branch?: string | null): Start | undefined => useStarts(branch).find((s) => s.sells);
