import type { ModuleSamples } from "@app/framework/types";

export const samples: ModuleSamples = {
  counts: {
    customers: { rank: 30, ar: ["عميل واحد", "عميلين", "{n} عملاء", "{n} عميل"], en: ["1 customer", "{n} customers"] },
    suppliers: { rank: 40, ar: ["مورد واحد", "موردين اتنين", "{n} موردين", "{n} مورد"], en: ["1 supplier", "{n} suppliers"] },
  },
};
