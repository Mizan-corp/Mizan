// How many deliveries of goods, in words: on the purchases page and where a month is closed.
import { addErpStrings, type useErpText } from "@app/lib/erpStrings";

addErpStrings({
  "استلام واحد": "1 delivery",
  "استلامين": "2 deliveries",
  "{n} استلامات": "{n} deliveries",
  "{n} استلام": "{n} deliveries",
});

export function deliveries(n: number, { t, tf }: Pick<ReturnType<typeof useErpText>, "t" | "tf">): string {
  return n === 1 ? t("استلام واحد") : n === 2 ? t("استلامين") : tf(n % 100 >= 3 && n % 100 <= 10 ? "{n} استلامات" : "{n} استلام", { n });
}
