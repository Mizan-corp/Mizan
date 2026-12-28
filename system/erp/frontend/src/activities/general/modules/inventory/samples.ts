import type { ModuleSamples } from "@app/framework/types";

export const samples: ModuleSamples = {
  counts: {
    products: { rank: 20, ar: ["صنف واحد", "صنفين", "{n} أصناف", "{n} صنف"], en: ["1 product", "{n} products"] },
    categories: { rank: 80, ar: ["تصنيف واحد", "تصنيفين", "{n} تصنيفات", "{n} تصنيف"], en: ["1 category", "{n} categories"] },
    subcategories: { rank: 81, ar: ["تصنيف فرعي واحد", "تصنيفين فرعيين", "{n} تصنيفات فرعية", "{n} تصنيف فرعي"], en: ["1 subcategory", "{n} subcategories"] },
    warehouses: { rank: 82, ar: ["فرع واحد", "فرعين", "{n} فروع", "{n} فرع"], en: ["1 branch", "{n} branches"] },
  },
};
