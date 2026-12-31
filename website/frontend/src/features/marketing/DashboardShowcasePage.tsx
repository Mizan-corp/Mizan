import { useState } from "react";
import { motion } from "motion/react";
import { BarChart3, Boxes, Globe, ScanLine, ShoppingBag, Wrench } from "lucide-react";
import { MarketingLayout } from "./MarketingLayout";
import { useTranslation } from "@/i18n";
import { ProductScreen, SAMPLE_NOTE, SCREENS, type ScreenName } from "./components/ProductScreen";

const TABS: { screen: ScreenName; icon: typeof Boxes; ar: string; en: string; textAr: string; textEn: string }[] = [
  {
    screen: "till", icon: ScanLine, ar: "الكاشير", en: "Till",
    textAr: "الأصناف بصورها، والفاتورة بجانبها. تقرأ الباركود أو تضغط على الصورة.",
    textEn: "Products with their photos, and the sale beside them. Scan a barcode or tap a photo.",
  },
  {
    screen: "products", icon: Boxes, ar: "الأصناف", en: "Products",
    textAr: "آخر عمود هو زر الموقع: تفتحه فيظهر الصنف على موقعك.",
    textEn: "The last column is the website switch: turn it on and the product is on your site.",
  },
  {
    screen: "shop", icon: Globe, ar: "موقع المحل", en: "Shop website",
    textAr: "نفس الأصناف كما يراها الزبون، بألوان تختارها.",
    textEn: "The same products as a customer sees them, in the colours you choose.",
  },
  {
    screen: "repairs", icon: Wrench, ar: "الصيانة", en: "Repairs",
    textAr: "كل جهاز بكوده ومرحلته. القسم تضيفه من صفحة «شكل الشغل».",
    textEn: "Each device with its code and stage. You add this section from the “How you work” page.",
  },
  {
    screen: "stock", icon: ShoppingBag, ar: "المخزون", en: "Stock",
    textAr: "قيمة البضاعة، والأصناف التي وصلت إلى حد الطلب.",
    textEn: "What your goods are worth, and the products at their reorder level.",
  },
  {
    screen: "day", icon: BarChart3, ar: "اليوم", en: "The day",
    textAr: "أول شاشة تفتحها: مبيعات اليوم والوردية والنواقص.",
    textEn: "The first screen you open: the day's sales, the shift and what's running low.",
  },
];

export default function DashboardShowcasePage() {
  const { locale } = useTranslation();
  const isAr = locale === "ar";
  const [active, setActive] = useState(0);
  const tab = TABS[active];

  return (
    <MarketingLayout>
      <div className="py-12 sm:py-20 bg-[#FAF6F0] text-[#262321] transition-colors">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 space-y-10">
          <div className="mx-auto max-w-3xl text-center space-y-4">
            <h1 className="text-balance font-display text-4xl sm:text-5xl font-normal text-[#262321] leading-[1.35]">
              {isAr ? "شاشات ميزان كما هي" : "Mizan's screens, as they are"}
            </h1>
            <p className="mx-auto max-w-2xl text-sm sm:text-base text-[#55504D] leading-relaxed">
              {isAr
                ? "صور من محل تجريبي على ميزان، بأصناف وأرقام غير حقيقية. ولتجرّبها بنفسك، ابدأ التجربة المجانية."
                : "Pictures from a sample shop on Mizan, with made-up products and numbers. To use them yourself, start the free trial."}
            </p>

            <div className="pt-2 flex justify-center">
              <div className="flex flex-wrap justify-center gap-1 rounded-3xl border border-[#E7D6C1] bg-white p-1.5 shadow-xs">
                {TABS.map((t, i) => {
                  const Icon = t.icon;
                  const selected = i === active;
                  return (
                    <button
                      key={t.screen}
                      type="button"
                      onClick={() => setActive(i)}
                      aria-pressed={selected}
                      className={`relative z-10 flex min-h-[40px] items-center gap-2 rounded-full px-4 py-2 text-xs font-bold transition-colors ${
                        selected ? "text-white" : "text-[#55504D] hover:text-[#262321]"
                      }`}
                    >
                      {selected && (
                        <motion.div
                          layoutId="screenPill"
                          transition={{ type: "spring", stiffness: 450, damping: 30 }}
                          className="absolute inset-0 rounded-full bg-[#651E2C] shadow-xs z-[-1]"
                        />
                      )}
                      <Icon className="size-3.5" />
                      <span>{isAr ? t.ar : t.en}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          <figure className="mx-auto max-w-5xl space-y-3">
            <div className="rounded-3xl border border-[#E7D6C1] bg-white overflow-hidden shadow-2xl">
              <ProductScreen key={tab.screen} name={tab.screen} eager className="block w-full h-auto" />
            </div>
            <figcaption className="space-y-1 text-center">
              <p className="text-sm sm:text-base font-semibold text-[#262321]">{isAr ? tab.textAr : tab.textEn}</p>
              <p className="text-xs text-[#77716E]">
                {isAr ? SAMPLE_NOTE.ar : SAMPLE_NOTE.en}
                {!isAr && "arabicOnly" in SCREENS[tab.screen] && " This screen is still in Arabic."}
              </p>
            </figcaption>
          </figure>
        </div>
      </div>
    </MarketingLayout>
  );
}
