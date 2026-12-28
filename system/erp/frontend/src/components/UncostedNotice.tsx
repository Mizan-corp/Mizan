// «من غير تكلفة»: goods sold before anyone wrote what they cost count their whole price as profit, so
// every screen that shows a profit says how much of it that is.
import { AlertTriangle } from "lucide-react";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";

/** What the profit reports answer about them; `without_cost` products still have no cost. */
export interface Uncosted { sales: string; products: number; without_cost: number }

addErpStrings({
  "الربح هنا أعلى من الحقيقي: فيه مبيعات بـ {sales} من غير تكلفة ({products}).": "This profit is higher than the real one: {sales} of sales have no cost ({products}).",
  "اكتب تكلفة الصنف في صفحته، وربح مبيعاته هيتصحّح.": "Write the product's cost on its page and the profit of its sales is corrected.",
  "صنف واحد": "1 product",
  "صنفين": "2 products",
  "{n} أصناف": "{n} products",
  "{n} صنف": "{n} products",
});

/** `dir="auto"`: the finance and reports pages are still Arabic, right to left, in English mode. */
export function UncostedNotice({ uncosted }: { uncosted?: Uncosted }) {
  const cur = useCurrency();
  const { t, tf } = useErpText();
  if (!uncosted?.products) return null;
  const n = uncosted.products;
  const products = n === 1 ? t("صنف واحد") : n === 2 ? t("صنفين") : tf(n % 100 >= 3 && n % 100 <= 10 ? "{n} أصناف" : "{n} صنف", { n });
  return (
    <p role="status" className="flex items-start gap-2 rounded-xl border border-amber-500/40 bg-amber-500/5 px-4 py-2.5 text-xs text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
      <AlertTriangle className="size-4 shrink-0" aria-hidden />
      <span dir="auto">
        {tf("الربح هنا أعلى من الحقيقي: فيه مبيعات بـ {sales} من غير تكلفة ({products}).", { sales: moneyIn(uncosted.sales, cur), products })}
        {uncosted.without_cost > 0 && <> {t("اكتب تكلفة الصنف في صفحته، وربح مبيعاته هيتصحّح.")}</>}
      </span>
    </p>
  );
}
