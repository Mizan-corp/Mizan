import type { SettingsViewProps } from "@app/framework/settings/types";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { lineTax, rateOf, useVat } from "@app/lib/vat";

addErpStrings({
  "مثال على فاتورة": "An invoice, for example",
  "سعر الصنف عندك": "Your item's price",
  "قبل الضريبة": "Before tax",
  "ضريبة {rate}%": "Tax {rate}%",
  "العميل بيدفع": "The customer pays",
});

/** What the two switches above do to one item, worked out by the same rule as a sale. Nothing while the shop isn't registered. */
export default function VatSample({ values }: SettingsViewProps) {
  const { t, tf } = useErpText();
  const vat = useVat(), currency = useCurrency();
  const rate = rateOf(vat.data, vat.data?.default_code);
  if (values["settings.vat_registered"] !== true || !rate) return null;
  // At 14%, an item at 114 is 100 and 14.
  const price = 100 + rate, line = lineTax(price, "standard", rate, true, values["settings.prices_include_vat"] !== false);
  const rows = [[t("سعر الصنف عندك"), price], [t("قبل الضريبة"), line.net], [tf("ضريبة {rate}%", { rate }), line.tax], [t("العميل بيدفع"), line.gross]] as const;
  return (
    <section aria-labelledby="vat-sample" className="max-w-[47.5rem] overflow-hidden rounded-lg border border-border bg-card text-sm">
      <h2 id="vat-sample" className="border-b border-border px-4 pt-3.5 pb-2.5 text-base font-semibold sm:px-5">{t("مثال على فاتورة")}</h2>
      <dl aria-live="polite" className="px-4 py-2 sm:px-5">
        {rows.map(([name, amount], i) => (
          <div key={name} className={i === rows.length - 1 ? "mt-1 flex justify-between gap-6 border-t border-border py-2.5 font-semibold" : "flex justify-between gap-6 py-1.5"}>
            <dt className={i === rows.length - 1 ? "" : "text-muted-foreground"}>{name}</dt><dd className="num">{moneyIn(amount, currency)}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
