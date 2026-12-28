import { ApiError } from "@/lib/api";
import { PLANS as SHARED_PLANS } from "@/lib/plans";

const egp = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const count = new Intl.NumberFormat("en-US");
const dateFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const dateTimeFmt = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});
const rel = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

export const money = (v: number | null | undefined) => `EGP ${egp.format(Math.round(v ?? 0))}`;
/** Whole pounds without decimals, anything else with two: what was received is shown to the piastre. */
export const exactMoney = (v: number) => `EGP ${v.toLocaleString("en-US", { minimumFractionDigits: Number.isInteger(v) ? 0 : 2, maximumFractionDigits: 2 })}`;
export const num = (v: number | null | undefined) => count.format(v ?? 0);
export const date = (iso: string | null | undefined) => (iso ? dateFmt.format(new Date(iso)) : "—");
export const dateTime = (iso: string | null | undefined) => (iso ? dateTimeFmt.format(new Date(iso)) : "—");

/** A day in Cairo as a date input writes it ("2026-12-28"): the API's own day, whatever this computer's clock is set to. */
export const cairoDay = (offset = 0) => new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo" }).format(Date.now() + offset * 86_400_000);

export function ago(iso: string | null | undefined): string {
  if (!iso) return "never";
  const s = (new Date(iso).getTime() - Date.now()) / 1000;
  const a = Math.abs(s);
  if (a < 60) return "just now";
  if (a < 3600) return rel.format(Math.round(s / 60), "minute");
  if (a < 86400) return rel.format(Math.round(s / 3600), "hour");
  if (a < 86400 * 30) return rel.format(Math.round(s / 86400), "day");
  if (a < 86400 * 365) return rel.format(Math.round(s / (86400 * 30)), "month");
  return rel.format(Math.round(s / (86400 * 365)), "year");
}

export const plural = (n: number, one: string, many = `${one}s`) => `${num(n)} ${n === 1 ? one : many}`;

export function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 0) return "Can't reach the admin API. Check your connection and try again.";
    // Server messages are English; anything else falls back to the status.
    return /[\u0600-\u06FF]/.test(e.message) ? `Request failed (${e.status})` : e.message;
  }
  return e instanceof Error ? e.message : "Something went wrong";
}

// ─── Labels ────────────────────────────────────────────────────────────────

// From the plans file (app/catalog/plans.json): short English name and monthly price (null: by agreement).
export const PLANS: Record<string, { label: string; price: number | null }> = Object.fromEntries(
  SHARED_PLANS.map((p) => [p.id, { label: p.short.en, price: p.price_egp }]),
);
export const planLabel = (p: string) => PLANS[p]?.label ?? p;
/** What a plan costs, for the plan menus and the workspace page. */
export const planPrice = (price: number | null) => (price == null ? "by agreement" : price ? `${money(price)}/month` : "free");

export const METHODS: Record<string, string> = {
  instapay: "InstaPay",
  wallet: "Mobile wallet",
  bank_transfer: "Bank transfer",
  cash: "Cash",
  paymob: "Paymob (online)",
  card: "Card",
  vodafone_cash: "Vodafone Cash",
  fawry: "Fawry",
  bank: "Bank transfer",
  manual: "By hand",
};
export const methodLabel = (m: string) => METHODS[m] ?? m;

const SECTORS: Record<string, string> = {
  fashion: "Fashion retail",
  retail: "Retail",
  restaurant: "Restaurant & café",
  pharmacy: "Pharmacy",
  consulting: "Consulting & accounting",
  school: "School",
  wholesale: "Wholesale",
  logistics: "Logistics",
  warehousing: "3PL warehousing",
  ecommerce: "E-commerce",
  healthcare: "Clinic & hospital",
  legal: "Law firm",
  travel: "Travel agency",
  hotel: "Hotel",
  gym: "Gym",
  salon: "Salon & spa",
  agency: "Creative agency",
  maintenance: "Field service",
  manufacturing: "Manufacturing",
  food: "Food production",
  pharmaceuticals: "Pharma manufacturing",
  printing: "Printing & packaging",
  construction: "Construction",
  property: "Real estate",
  agriculture: "Agriculture",
  energy: "Energy",
  banking: "Banking",
  insurance: "Insurance",
  government: "Government & NGO",
  entertainment: "Entertainment",
  petroleum: "Oil & gas",
  services: "Services",
  plumbing: "Plumbing supplies",
  electrical: "Electrical supplies",
  tiles: "Tiles",
  paint: "Paint",
  electronics: "Repair & electronics shop",
  dental: "Dental clinic",
};
/** An activity's name: Mizan's from the list, a developer's from `name` (ADR-012). */
export const sectorLabel = (s: string, name?: string | null) => SECTORS[s] ?? name ?? s.replace(/_/g, " ");
export const SECTOR_OPTIONS = Object.entries(SECTORS).slice(0, 30);

// Module families (system/core/backend/app/catalog/families.json).
const CATEGORIES: Record<string, string> = {
  general: "General",
  commerce: "Commerce",
  food_hospitality: "Food & hospitality",
  health: "Health",
  education: "Education",
  services: "Services",
  logistics: "Logistics",
  industry: "Industry",
  projects: "Projects, real estate & energy",
  institutions: "Financial & public institutions",
};
export const categoryLabel = (c: string) => CATEGORIES[c] ?? c.replace(/_/g, " ");

const ARABIC = /[\u0600-\u06FF]/;
export function moduleLabel(m: { id: string; name: string; name_en: string }): string {
  if (m.name_en && !ARABIC.test(m.name_en)) return m.name_en;
  const inParens = m.name.match(/\(([^)]*[A-Za-z][^)]*)\)/);
  return inParens ? inParens[1] : m.id;
}

export const MODES: Record<string, { label: string; short: string }> = {
  cloud_saas: { label: "Cloud", short: "Cloud" },
  desktop: { label: "Single device", short: "Desktop" },
  lan: { label: "Local network (LAN)", short: "LAN" },
};
export const modeLabel = (m: string) => MODES[m]?.label ?? m;

export type Tone = "ok" | "warn" | "bad" | "info" | "mute" | "ox";

export function trialText(daysLeft: number | null | undefined): { text: string; tone: Tone } {
  if (daysLeft == null) return { text: "Trial", tone: "info" };
  if (daysLeft < 0) return { text: `Trial ended ${plural(-daysLeft, "day")} ago`, tone: "bad" };
  if (daysLeft === 0) return { text: "Trial ends today", tone: "warn" };
  return { text: `Trial · ${plural(daysLeft, "day")} left`, tone: daysLeft <= 3 ? "warn" : "info" };
}

/** Activity signal from the last sale. */
export function pulse(lastSaleIso: string | null | undefined): { tone: Tone; label: string } {
  if (!lastSaleIso) return { tone: "mute", label: "No sales yet" };
  const hours = (Date.now() - new Date(lastSaleIso).getTime()) / 3_600_000;
  if (hours <= 24) return { tone: "ok", label: `Sold ${ago(lastSaleIso)}` };
  if (hours <= 24 * 7) return { tone: "warn", label: `Last sale ${ago(lastSaleIso)}` };
  return { tone: "mute", label: `Quiet since ${date(lastSaleIso)}` };
}
