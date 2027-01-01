// «من غير تكلفة»: goods sold before anyone wrote what they cost count their whole price as profit, so
// every screen that shows a profit says how much of it that is, and opens the products that need a cost.
import { AlertTriangle } from "lucide-react";
import { Link } from "react-router-dom";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { useAuth } from "@/stores/auth";

/** What the profit reports answer about them. `without_cost` of them still have no cost; `product_ids`
 * names those, the ones that sold most first (100 at most). */
export interface Uncosted { sales: string; products: number; without_cost: number; product_ids: string[] }

const MISSING = "الربح هنا أعلى من الحقيقي: مبيعات بـ {sales} محسوبة مكسب كامل، عشان مفيش تكلفة مكتوبة لـ {products}. اكتبها، وربح المبيعات دي هيتصحّح.";
const MISSING_CLOSED = "الربح هنا أعلى من الحقيقي: مبيعات بـ {sales} محسوبة مكسب كامل، عشان مفيش تكلفة مكتوبة لـ {products}. اكتبها، واللي اتباع منها في شهر مقفول تكلفته هتتحسب يوم ما تكتبها.";
const WRITTEN_LATER = "الربح هنا أعلى من الحقيقي: مبيعات بـ {sales} محسوبة مكسب كامل، لأنها اتباعت قبل ما تكلفتها تتكتب.";

addErpStrings({
  [MISSING]: "This profit is higher than the real one: {sales} of sales count as full profit, because no cost is written for {products}. Write it, and the profit of those sales is corrected.",
  [MISSING_CLOSED]: "This profit is higher than the real one: {sales} of sales count as full profit, because no cost is written for {products}. Write it, and what was sold in a closed month counts on the day you write it.",
  [WRITTEN_LATER]: "This profit is higher than the real one: {sales} of sales count as full profit, because they were sold before their cost was written.",
  "صنف واحد": "1 product",
  "صنفين": "2 products",
  "{n} أصناف": "{n} products",
  "{n} صنف": "{n} products",
});

/** `closed`: the month it begins in is closed, and keeps the profit it was closed with. */
export function UncostedNotice({ uncosted, closed = false }: { uncosted?: Uncosted; closed?: boolean }) {
  const cur = useCurrency();
  const { t, tf } = useErpText();
  const { tenantTo } = useTenantNav();
  const mayOpen = useAuth((s) => s.can("inventory"));
  if (!uncosted?.products) return null;
  const n = uncosted.without_cost;
  const products = n === 1 ? t("صنف واحد") : n === 2 ? t("صنفين") : tf(n % 100 >= 3 && n % 100 <= 10 ? "{n} أصناف" : "{n} صنف", { n });
  const [before, after] = tf(!n ? WRITTEN_LATER : closed ? MISSING_CLOSED : MISSING, { sales: moneyIn(uncosted.sales, cur) }).split("{products}");
  return (
    <p role="status" className="flex items-start gap-2 rounded-xl border border-amber-500/40 bg-amber-500/5 px-4 py-2.5 text-xs text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
      <AlertTriangle className="size-4 shrink-0" aria-hidden />
      <span>
        {before}
        {n > 0 && (mayOpen
          ? <Link to={tenantTo(`/products?no_cost=${uncosted.product_ids.join(",")}`)} className="font-bold underline">{products}</Link>
          : products)}
        {after}
      </span>
    </p>
  );
}
