// A customer's balance in words, the same at the till and on the customers page.
import type Decimal from "decimal.js";
import { D, moneyEGP } from "@/lib/format";
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({ "ليه عندك {amount}": "{amount} in credit" });

/** What a customer has left with the shop, when his balance is below zero; null when he owes or is settled. */
export const inCredit = (balance: string | number | Decimal, tf: (ar: string, vars: { amount: string }) => string): string | null =>
  D(balance).lt(0) ? tf("ليه عندك {amount}", { amount: moneyEGP(D(balance).neg()) }) : null;
