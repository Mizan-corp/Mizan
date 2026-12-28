import type { ModuleSamples } from "@app/framework/types";
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "عندك هنا: {sales} بتاعتك، وفيها {products} من الأصناف التجريبية.": "Here: {sales} of yours, with {products} from the samples.",
});

export const samples: ModuleSamples = {
  counts: {
    sales: { rank: 10, ar: ["فاتورة واحدة", "فاتورتين", "{n} فواتير", "{n} فاتورة"], en: ["1 sale", "{n} sales"] },
  },
  note: ({ sales, products }, { tf, count }) => tf("عندك هنا: {sales} بتاعتك، وفيها {products} من الأصناف التجريبية.",
    { sales: count("sales", Number(sales)), products: count("products", Number(products)) }),
};
