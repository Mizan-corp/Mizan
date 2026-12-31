// The workspace's currency (الإعدادات → العملة, GET /settings): screens show money with it instead
// of a hard-coded "ج.م". The setting is free text; ISO codes get their Arabic short name.
import type Decimal from "decimal.js";
import { useQuery } from "@tanstack/react-query";
import { useI18nStore } from "@/i18n";
import { api } from "@/lib/api";
import { money } from "@/lib/format";

const NAMES: Record<string, string> = {
  EGP: "ج.م", SAR: "ر.س", AED: "د.إ", KWD: "د.ك", QAR: "ر.ق", BHD: "د.ب", OMR: "ر.ع", JOD: "د.أ", USD: "$", EUR: "€",
};

/** The short name shown after an amount: the Egyptian pound when nothing is set. In English, the code itself. */
export function currencyLabel(raw: string | null | undefined, english = false): string {
  const v = (raw ?? "").trim() || "EGP";
  if (english && /^[a-z]{3}$/i.test(v)) return v.toUpperCase();
  return NAMES[v.toUpperCase()] ?? v;
}

/** The three-letter code of what the shop wrote, a code or a name shown after an amount; null for any other words. */
export function currencyCode(raw: string | null | undefined): string | null {
  const v = (raw ?? "").trim() || "EGP";
  return /^[a-z]{3}$/i.test(v) ? v.toUpperCase() : Object.keys(NAMES).find((code) => NAMES[code] === v) ?? null;
}

/** An amount with the currency: "1,234.50 ج.م". */
export function moneyIn(value: string | number | Decimal | null | undefined, currency: string): string {
  return `${money(value)} ${currency}`;
}

export function useCurrency(): string {
  const english = useI18nStore((s) => s.locale) === "en";
  const q = useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get<{ currency?: string }>("/settings"),
    staleTime: 5 * 60_000,
  });
  return currencyLabel(q.data?.currency, english);
}

/** The code of the shop's currency; null when it isn't known: still loading, not read, or written in other words. */
export function useCurrencyCode(): string | null {
  const q = useQuery({ queryKey: ["settings"], queryFn: () => api.get<{ currency?: string }>("/settings"), staleTime: 5 * 60_000 });
  return q.data ? currencyCode(q.data.currency) : null;
}
