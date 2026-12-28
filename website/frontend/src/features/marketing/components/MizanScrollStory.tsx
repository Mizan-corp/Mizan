import { useEffect, useRef, useState } from "react";
import { motion, AnimatePresence, useReducedMotion } from "motion/react";
import { Globe, ShoppingCart, Store, Wallet, Wrench } from "lucide-react";
import { useTranslation } from "@/i18n";
import { EASINGS, DURATIONS } from "@/lib/motion";
import { ProductScreen, SCREENS, type ScreenName } from "./ProductScreen";

interface StoryStep {
  id: string;
  badgeAr: string;
  badgeEn: string;
  titleAr: string;
  titleEn: string;
  descAr: string;
  descEn: string;
  icon: typeof ShoppingCart;
  screen: ScreenName;
}

const STEPS: StoryStep[] = [
  {
    id: "till",
    badgeAr: "الصباح: البيع",
    badgeEn: "Morning: a sale",
    titleAr: "تبيع بالباركود، والمخزون يُخصم مع الفاتورة",
    titleEn: "Scan, sell, and the stock goes down with the invoice",
    descAr:
      "تقرأ الباركود أو تضغط على صورة الصنف. يدفع الزبون كاش أو من المحفظة أو جزءًا من كل واحدة، وميزان يسجّل كل مبلغ في مكانه. ولو انقطع الإنترنت، يكمل الكاشير ويرسل الفواتير عندما يرجع.",
    descEn:
      "Scan the barcode or click the product's photo. The customer pays in cash, from a mobile wallet, or part of each, and Mizan records every amount where it belongs. If the internet drops, the till keeps going and sends the invoices when it's back.",
    icon: ShoppingCart,
    screen: "till-phone",
  },
  {
    id: "repair",
    badgeAr: "الظهر: الصيانة",
    badgeEn: "Midday: a repair",
    titleAr: "كل جهاز له تذكرة وكود من وقت استلامه",
    titleEn: "Every device gets a ticket and a code when you take it in",
    descAr:
      "تكتب اسم العميل والجهاز والعطل، وتطبع إيصال استلام بشروط محلك. وعندما يجهز الجهاز، تفتح واتساب والرسالة مكتوبة، وأنت ترسلها من رقم محلك. وعلى موقعك، يكتب العميل الكود ورقمه فيعرف إلى أي مرحلة وصل جهازه، ويوافق على سعر التصليح.",
    descEn:
      "Write down the customer, the device and the fault, and print an intake receipt with your shop's own terms. When it's ready, one tap opens WhatsApp with the message written, and you send it from your shop's number. On your website, customers enter the code and their phone number to see which stage their device has reached and approve the repair price.",
    icon: Wrench,
    screen: "ticket",
  },
  {
    id: "order",
    badgeAr: "العصر: طلب من الموقع",
    badgeEn: "Afternoon: a website order",
    titleAr: "الطلب عندك باسم الزبون وعنوانه وسعر توصيله",
    titleEn: "The order arrives with the name, the address and the delivery price",
    descAr:
      "تراجعه وتؤكده، فتُخصم البضاعة من المخزن. وتغيّر المرحلة عندما يخرج للتوصيل وعندما يُسلَّم.",
    descEn:
      "Check it and confirm it, and the goods come out of your stock. Move it along when it leaves for delivery and when it's handed over.",
    icon: Globe,
    screen: "orders",
  },
  {
    id: "drawer",
    badgeAr: "آخر اليوم: الدرج",
    badgeEn: "Closing time: the drawer",
    titleAr: "تغلق الوردية وتعرف الفرق",
    titleEn: "Close the shift and see the difference",
    descAr:
      "تبدأ الوردية بالعهدة. وفي آخرها تعدّ الفلوس وتكتب المبلغ، فيقارنه ميزان بما يجب أن يكون في الدرج ويظهر الفرق. وتطبع ورقة التسليم.",
    descEn:
      "The shift starts with a float. At the end you count the cash and type the total; Mizan compares it with what the drawer should hold and shows the gap. Then you print the handover sheet.",
    icon: Wallet,
    screen: "shift",
  },
];

export function MizanScrollStory() {
  const { locale } = useTranslation();
  const isAr = locale === "ar";
  const shouldReduceMotion = useReducedMotion();

  const [activeStep, setActiveStep] = useState(0);
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLDivElement>(null);

  const steps = STEPS;

  // GSAP ScrollTrigger setup for pinned desktop narrative
  useEffect(() => {
    if (shouldReduceMotion) return;

    // Only apply desktop pinning if screen >= 1024px
    const isDesktop = window.matchMedia("(min-width: 1024px)").matches;
    if (!isDesktop || !triggerRef.current) return;

    // GSAP loads only on desktop, where the story is pinned, and after the page is up.
    let ctx: { revert: () => void } | null = null;
    let cancelled = false;
    void import("@/lib/gsap").then(({ gsap, ScrollTrigger }) => {
      if (cancelled) return;
      ctx = gsap.context(() => {
        ScrollTrigger.create({
          trigger: triggerRef.current,
          start: "top 15%",
          end: "bottom 85%",
          scrub: 0.5,
          onUpdate: (self) => {
            const progress = self.progress;
            const stepIndex = Math.min(
              Math.floor(progress * steps.length),
              steps.length - 1
            );
            setActiveStep(stepIndex);
          },
        });
      }, triggerRef);
    });

    return () => {
      cancelled = true;
      ctx?.revert();
    };
  }, [shouldReduceMotion, steps.length]);

  return (
    <div ref={containerRef} className="relative py-16 sm:py-24">
      {/* Section Masthead */}
      <div className="max-w-3xl mx-auto text-center space-y-3 mb-12 sm:mb-16">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-[#DECFC0] bg-[#FAF0E4] text-xs font-semibold text-[#651E2C]">
          <Store className="size-3.5" />
          <span>
            {isAr
              ? "يوم في المحل"
              : "A day in the shop"}
          </span>
        </div>
        <h2 className="text-3xl sm:text-4xl font-bold text-[#262321] font-display">
          {isAr
            ? "من أول بيعة إلى إغلاق الدرج"
            : "From the first sale to closing the drawer"}
        </h2>
        <p className="text-sm sm:text-base text-[#77716E] leading-relaxed">
          {isAr
            ? "أربعة مواقف من يوم محل كمبيوتر وصيانة. الشاشات من ميزان، والبيانات لمحل تجريبي."
            : "Four moments in the day of a computer and repair shop. The screens are Mizan's, and the data is a sample shop's."}
        </p>
      </div>

      {/* Pinned Container */}
      <div
        ref={triggerRef}
        className="max-w-6xl mx-auto grid grid-cols-1 lg:grid-cols-12 gap-8 items-start"
      >
        {/* Sticky Visual Stage Frame (5 Columns) */}
        <div className="lg:col-span-5 lg:sticky lg:top-28">
          <div className="relative rounded-3xl border border-[#E7D6C1] bg-[#FFFFFF] p-6 sm:p-8 shadow-2xl overflow-hidden min-h-[380px] flex flex-col justify-between">
            {/* Visual Content with Smooth AnimatePresence */}
            <div className="my-auto py-4">
              <AnimatePresence mode="wait">
                <motion.div
                  key={steps[activeStep].id}
                  initial={{ opacity: 0, scale: 0.96 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 1.04 }}
                  transition={{ duration: DURATIONS.normal, ease: EASINGS.editorial }}
                >
                  <ProductScreen name={steps[activeStep].screen} className="block w-full h-auto rounded-xl border border-[#E6DCD2]" />
                  {!isAr && "arabicOnly" in SCREENS[steps[activeStep].screen] && (
                    <p className="pt-2 text-[11px] text-[#77716E]">This screen is still in Arabic.</p>
                  )}
                </motion.div>
              </AnimatePresence>
            </div>

            {/* Stage Stepper Dots */}
            <div className="flex items-center justify-between pt-4 border-t border-[#E6DCD2] text-xs">
              <span dir="ltr" className="text-[#77716E]">
                {activeStep + 1} / {steps.length}
              </span>
              <div className="flex gap-1.5">
                {steps.map((step, idx) => (
                  <button
                    key={idx}
                    onClick={() => setActiveStep(idx)}
                    aria-label={isAr ? step.titleAr : step.titleEn}
                    aria-current={activeStep === idx ? "step" : undefined}
                    className={`h-2 rounded-full transition-all ${
                      idx === activeStep
                        ? "w-8 bg-[#651E2C]"
                        : "w-2 bg-[#E7D6C1] hover:bg-[#B86B76]"
                    }`}
                  />
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* Narrative Flowing Cards (7 Columns) */}
        <div className="lg:col-span-7 space-y-6">
          {steps.map((step, idx) => {
            const isActive = idx === activeStep;
            const Icon = step.icon;

            return (
              <motion.div
                key={step.id}
                onClick={() => setActiveStep(idx)}
                className={`cursor-pointer rounded-2xl p-6 sm:p-7 border transition-all duration-300 ${
                  isActive
                    ? "bg-[#FFFFFF] border-[#651E2C] shadow-lg ring-1 ring-[#651E2C]/20"
                    : "bg-[#FAF6F0]/60 border-[#E7D6C1] hover:bg-[#FFFFFF] hover:border-[#DECFC0]"
                }`}
                whileHover={shouldReduceMotion ? undefined : { x: isAr ? -4 : 4 }}
              >
                <div className="flex items-start gap-4">
                  <div
                    className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 transition-colors ${
                      isActive
                        ? "bg-[#651E2C] text-[#FAF6F0]"
                        : "bg-[#FAF0E4] text-[#651E2C]"
                    }`}
                  >
                    <Icon className="size-5" />
                  </div>

                  <div className="space-y-2 flex-1">
                    <span
                      className={`text-xs font-bold uppercase tracking-wider ${
                        isActive ? "text-[#651E2C]" : "text-[#77716E]"
                      }`}
                    >
                      {isAr ? step.badgeAr : step.badgeEn}
                    </span>

                    <h3 className="text-lg sm:text-xl font-bold text-[#262321] leading-snug">
                      {isAr ? step.titleAr : step.titleEn}
                    </h3>

                    <p className="text-sm text-[#77716E] leading-relaxed">
                      {isAr ? step.descAr : step.descEn}
                    </p>
                  </div>
                </div>
              </motion.div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
