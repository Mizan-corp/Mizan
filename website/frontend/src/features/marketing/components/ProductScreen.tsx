import { useTranslation } from "@/i18n";
import { assetUrl } from "@/lib/utils";

type Text = { ar: string; en: string };
interface Screen {
  width: number;
  height: number;
  alt: Text;
  /** Screens Mizan itself still shows in Arabic only: the English page shows the Arabic one. */
  arabicOnly?: boolean;
}

/** Real screens of Mizan, taken from a sample shop (public/assets/marketing/screens/<name>-<lang>.webp). */
export const SCREENS = {
  till: { width: 1400, height: 993, arabicOnly: true, alt: { ar: "شاشة الكاشير: الأصناف بصورها وفاتورة فيها ثلاثة أصناف", en: "The till: products with their photos and a sale of three items (in Arabic)" } },
  "till-phone": { width: 760, height: 739, arabicOnly: true, alt: { ar: "أصناف الكاشير بصورها وأسعارها", en: "The till's products with their photos and prices (in Arabic)" } },
  shop: { width: 1240, height: 1120, alt: { ar: "الصفحة الرئيسية لموقع محل تجريبي", en: "A sample shop's home page" } },
  "product-phone": { width: 520, height: 1125, alt: { ar: "صفحة لابتوب على موقع المحل من الموبايل، بالسعر وزر الشراء", en: "A laptop's page on the shop's website, on a phone, with its price and a buy button" } },
  checkout: { width: 668, height: 760, alt: { ar: "إتمام الطلب: سعر التوصيل وموعد الوصول لكل منطقة", en: "Checkout: the delivery price and arrival dates of each area" } },
  products: { width: 1400, height: 993, alt: { ar: "قائمة الأصناف، ولكل صنف زر يظهره على الموقع", en: "The product list, with a switch that shows each product on the website" } },
  orders: { width: 760, height: 732, alt: { ar: "طلبات الموقع بحالة كل طلب وسعر توصيله", en: "Website orders with their stage and delivery price" } },
  repairs: { width: 1400, height: 623, alt: { ar: "تذاكر الصيانة ومرحلة كل جهاز", en: "Repair tickets and each device's stage" } },
  ticket: { width: 760, height: 732, alt: { ar: "تذكرة صيانة ورسالة واتساب مكتوبة وجاهزة للإرسال", en: "A repair ticket with its WhatsApp message written and ready to send" } },
  shift: { width: 760, height: 560, arabicOnly: true, alt: { ar: "إغلاق الوردية: المتوقع في الدرج والمعدود والعجز", en: "Closing a shift: the cash expected, the cash counted and what's missing (in Arabic)" } },
  stock: { width: 1400, height: 822, arabicOnly: true, alt: { ar: "المخزون: قيمته والأصناف التي وصلت إلى حد الطلب", en: "Stock: its value and the products at their reorder level (in Arabic)" } },
  day: { width: 1400, height: 509, arabicOnly: true, alt: { ar: "الشاشة الأولى: مبيعات اليوم والوردية والنواقص", en: "The first screen: the day's sales, the shift and what's running low (in Arabic)" } },
} satisfies Record<string, Screen>;

export type ScreenName = keyof typeof SCREENS;

export function ProductScreen({ name, className = "", eager = false }: { name: ScreenName; className?: string; eager?: boolean }) {
  const { locale } = useTranslation();
  const lang = locale === "ar" ? "ar" : "en";
  const screen: Screen = SCREENS[name];
  return (
    <img
      src={assetUrl(`assets/marketing/screens/${name}-${screen.arabicOnly ? "ar" : lang}.webp`)}
      alt={screen.alt[lang]}
      width={screen.width}
      height={screen.height}
      loading={eager ? undefined : "lazy"}
      decoding="async"
      className={className}
    />
  );
}

/** Said beside every screen: whose data it shows. */
export const SAMPLE_NOTE: Text = {
  ar: "شاشة حقيقية من ميزان. الأصناف والأرقام لمحل تجريبي.",
  en: "A real Mizan screen. The products and numbers are a sample shop's.",
};
