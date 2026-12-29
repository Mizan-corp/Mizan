// A service as the ERP and the website show it: its price in words and its icon.
import {
  BatteryCharging, Building2, Camera, Clock, Cpu, Fan, Globe, HardDriveDownload, Headphones, Heart, Home, KeyRound, Keyboard, Laptop,
  type LucideIcon, MemoryStick, Monitor, MonitorCog, Network, Package, PlugZap, ShieldCheck, Smartphone, Sparkles, Stethoscope, Truck, Wrench,
} from "lucide-react";
import { money } from "@/lib/format";
import type { useErpText } from "@app/lib/erpStrings";
import { currencyLabel } from "@app/lib/currency";
import "./helpdeskStrings";

export type PriceKind = "starting_at" | "fixed" | "quote";
export type ServiceValues = {
  name: string; name_en: string; description: string; description_en: string;
  starting_amount: string; currency: string; price_kind: PriceKind; icon: string;
};
export type Service = ServiceValues & { id: string; is_active: boolean };

/** The website's icons that suit a service (manifest.PAGE_ICONS), with their names. */
export const SERVICE_ICONS: Record<string, { icon: LucideIcon; name: string }> = {
  Wrench: { icon: Wrench, name: "مفتاح صيانة" },
  Stethoscope: { icon: Stethoscope, name: "فحص" },
  Laptop: { icon: Laptop, name: "لابتوب" },
  Smartphone: { icon: Smartphone, name: "موبايل" },
  Monitor: { icon: Monitor, name: "شاشة" },
  Keyboard: { icon: Keyboard, name: "كيبورد" },
  Cpu: { icon: Cpu, name: "معالج" },
  MemoryStick: { icon: MemoryStick, name: "رامات" },
  Fan: { icon: Fan, name: "مروحة" },
  BatteryCharging: { icon: BatteryCharging, name: "بطارية" },
  PlugZap: { icon: PlugZap, name: "شحن" },
  MonitorCog: { icon: MonitorCog, name: "برامج" },
  HardDriveDownload: { icon: HardDriveDownload, name: "بيانات" },
  KeyRound: { icon: KeyRound, name: "مفتاح" },
  Network: { icon: Network, name: "شبكة" },
  Camera: { icon: Camera, name: "كاميرا" },
  Headphones: { icon: Headphones, name: "دعم" },
  Building2: { icon: Building2, name: "شركات" },
  Home: { icon: Home, name: "منزل" },
  Truck: { icon: Truck, name: "توصيل" },
  Package: { icon: Package, name: "طرد" },
  ShieldCheck: { icon: ShieldCheck, name: "ضمان" },
  Clock: { icon: Clock, name: "موعد" },
  Globe: { icon: Globe, name: "إنترنت" },
  Heart: { icon: Heart, name: "عناية" },
  Sparkles: { icon: Sparkles, name: "تجميل" },
};

/** The price as a visitor reads it. No amount typed is no number: never "from 0". */
export function priceWords(price: Pick<ServiceValues, "price_kind" | "starting_amount" | "currency">, { t, tf }: Pick<ReturnType<typeof useErpText>, "t" | "tf">, locale: string): string {
  const free = !Number(price.starting_amount);
  if (price.price_kind === "quote" || (free && price.price_kind === "starting_at")) return t("حسب الحالة");
  if (free) return t("مجانًا");
  const amount = `${money(price.starting_amount)} ${locale === "en" ? price.currency : currencyLabel(price.currency)}`;
  return price.price_kind === "fixed" ? amount : tf("من {amount}", { amount });
}
