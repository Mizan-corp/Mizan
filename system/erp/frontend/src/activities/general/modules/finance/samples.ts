import { moneyEGP } from "@/lib/format";
import type { ModuleSamples } from "@app/framework/types";
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "رصيد الخزنة بعد المسح: {amount}، من غير الرصيد التجريبي.": "The safe will hold {amount}, without the sample balance.",
});

export const samples: ModuleSamples = {
  counts: {
    payment_wallets: { rank: 90, ar: ["محفظة واحدة", "محفظتين", "{n} محافظ", "{n} محفظة"], en: ["1 wallet", "{n} wallets"] },
  },
  note: ({ cash }, { tf }) => tf("رصيد الخزنة بعد المسح: {amount}، من غير الرصيد التجريبي.", { amount: moneyEGP(Number(cash)) }),
};
