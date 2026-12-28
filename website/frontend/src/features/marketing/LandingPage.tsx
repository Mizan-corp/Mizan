import { lazy, Suspense, useState } from "react";
import { Link } from "@app/seo/LocaleLink";
import { motion, useReducedMotion } from "motion/react";
import {
  ArrowRight,
  ArrowLeft,
  Check,
  ChevronDown,
  Users,
  ScanLine,
  Box,
  BarChart3,
  FileSpreadsheet,
  Layers,
  ShoppingBag,
  ToggleRight,
  Truck,
} from "lucide-react";
import { Button } from "@/components/kit/button";
import { MarketingLayout } from "./MarketingLayout";

// The page's heavy interactive parts are separate chunks and Suspense boundaries: the HTML has
// them already, and React brings each to life on its own, in small steps (ADR-016).
const MizanDashboardHeroMockup = lazy(() =>
  import("./components/MizanDashboardHeroMockup").then((m) => ({ default: m.MizanDashboardHeroMockup })),
);
const TillDemo = lazy(() =>
  import("./components/TillDemo").then((m) => ({ default: m.TillDemo })),
);
const MizanScrollStory = lazy(() => import("./components/MizanScrollStory").then((m) => ({ default: m.MizanScrollStory })));
import { MizanMagnetic } from "@/components/motion/MizanMagnetic";
import { ALL_ACTIVITIES, ANNUAL_MONTHS, HOW_TO_PAY, PLANS, SETUP, TRIAL_DAYS, TRIAL_SUMMARY } from "@/lib/plans";
import { useTranslation } from "@/i18n";
import { toOwnerPanel, useOwner } from "@app/lib/ownerSession";
import { useEntrance } from "@app/lib/entrance";
import { HOME_FAQS } from "./faqs";
import { NOT_YET } from "./notYet";
import { ProductScreen } from "./components/ProductScreen";

export default function LandingPage() {
  const { locale } = useTranslation();
  // Signed-in owners: the start buttons lead to their panel (/signup sends them there, #79).
  const owner = useOwner();
  const signedIn = !!owner;
  /** For a signed-in owner the calls to action open their panel (#79). */
  const toPanel = toOwnerPanel;
  const isAr = locale === "ar";
  const shouldReduceMotion = useReducedMotion();
  const heroCopyFrom = useEntrance(shouldReduceMotion ? false : { opacity: 0, y: 20 });
  const heroMockupFrom = useEntrance(shouldReduceMotion ? false : { opacity: 0, scale: 0.95 });

  const [billingCycle, setBillingCycle] = useState<"monthly" | "annual">("monthly");
  const [openFaqIndex, setOpenFaqIndex] = useState<number | null>(0);
  const [activeModuleTab, setActiveModuleTab] = useState<number>(0);

  const pricingPlans = PLANS.filter((p) => p.id !== "trial");
  const firstPrice = pricingPlans[0].price_egp?.toLocaleString("en-US");

  const toggleFaq = (idx: number) => {
    setOpenFaqIndex(openFaqIndex === idx ? null : idx);
  };

  const sections = [
    {
      id: "stock",
      titleAr: "المخزون",
      titleEn: "Stock",
      statsAr: "رصيد كل فرع وحده",
      statsEn: "Each branch on its own",
      descAr: "ترى رصيد الصنف في كل فرع، وكل حركة عليه بتاريخها: بيع أو مرتجع أو طلب من الموقع. وعندما يصل إلى الحد الذي حددته، يظهر في النواقص.",
      descEn: "See how many you have in each branch, and every movement with its date: a sale, a return or a website order. When a product reaches the level you set, it shows up in the low-stock list.",
      icon: Layers,
    },
    {
      id: "import",
      titleAr: "الأصناف من إكسل",
      titleEn: "Products from Excel",
      statsAr: "حتى 5,000 صف في الملف",
      statsEn: "Up to 5,000 rows a file",
      descAr: "ترفع الملف وتراجع النتيجة قبل تسجيلها. ولو في الملف خطأ، تتراجع عن الاستيراد كله قبل أن تبيع منه.",
      descEn: "Upload the file and check the result before it's saved. If the file was wrong, you can undo the whole import, as long as you haven't sold from it.",
      icon: FileSpreadsheet,
    },
    {
      id: "credit",
      titleAr: "العملاء والآجل",
      titleEn: "Customers and credit",
      statsAr: "من عليه فلوس، ومنذ متى",
      statsEn: "Who owes you, and since when",
      descAr: "تحدد لكل عميل حدًا، ويتوقف البيع الآجل له لو تجاوزه. والديون مقسمة حسب عمرها: 30 و60 و90 يومًا.",
      descEn: "Give each customer a limit, and credit sales to them stop once they pass it. Debts are grouped by age: 30, 60 and 90 days.",
      icon: Users,
    },
    {
      id: "suppliers",
      titleAr: "الموردون والمشتريات",
      titleEn: "Suppliers and purchases",
      statsAr: "كم عليك لكل مورد",
      statsEn: "What you owe each supplier",
      descAr: "تستلم أمر الشراء كله أو على دفعات، وتُحسب تكلفة الصنف مع كل استلام. وتعرف بكم اشتريته من قبل، ومن أي مورد.",
      descEn: "Receive a purchase order in one go or in parts, and the product's cost is worked out with each delivery. Look up what you paid for it before, and to whom.",
      icon: Box,
    },
    {
      id: "money",
      titleAr: "المصروفات والمرتبات والمحاسبة",
      titleEn: "Expenses, payroll and accounting",
      statsAr: "من الخزنة إلى الميزانية",
      statsEn: "From the safe to the balance sheet",
      descAr: "المصروف يخرج من الخزنة بعد اعتماده. والمرتب يُحسب من الحضور والتأخير والسلف. والمحاسبة الكاملة مغلقة في البداية، وتشغّلها عندما تحتاجها.",
      descEn: "An expense leaves the safe once it's approved. Pay is worked out from attendance, lateness and advances. Full accounting starts switched off, and you turn it on when you need it.",
      icon: BarChart3,
    },
  ];


  return (
    <MarketingLayout>
      <div className="flex flex-col">
        <section className="relative overflow-hidden bg-[#35151D] text-[#FAF6F0] hero-concentric-arcs pt-12 pb-16 lg:pt-20 lg:pb-24 border-b border-[#4A1520]">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 lg:gap-8 items-center">
              {/* Left Column (LTR) / Right Column (RTL): Copy & CTAs */}
              <motion.div
                initial={heroCopyFrom}
                animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
                transition={{ duration: 0.6 }}
                className="lg:col-span-5 space-y-6 text-start"
              >
                {/* Pill Tag */}
                <div className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-4 py-1.5 text-xs font-medium text-[#FAF6F0]/90 backdrop-blur-md">
                  <span className="h-2 w-2 shrink-0 rounded-full bg-[#D4626E]" />
                  <span>
                    {isAr
                      ? "لمحلات الكمبيوتر والإلكترونيات والصيانة، وأي محل يبيع بالقطعة أو بالمتر أو بالكيلو"
                      : "For computer, electronics and repair shops, and any shop selling by the piece, metre or kilo"}
                  </span>
                </div>

                {/* Display Headline with Signature Rose-Coral Emphasis */}
                <h1
                  className={`text-3xl sm:text-5xl font-normal text-[#FAF6F0] ${
                    isAr ? "font-serif-ar leading-[1.35]" : "font-serif-en tracking-tight leading-[1.15]"
                  }`}
                >
                  {/* Brand first for search engines and screen readers; invisible on screen. */}
                  <span className="sr-only">{isAr ? "ميزان ERP: " : "Mizan ERP: "}</span>
                  {isAr ? (
                    <>
                      المحل والورشة والموقع{" "}
                      <span className="whitespace-nowrap text-[#D4626E] font-semibold">في نظام واحد.</span>
                      <span className="text-xl sm:text-2xl lg:text-3xl leading-snug block mt-4 text-[#FAF6F0]/90">
                        تبيع في المحل، وتستلم أجهزة الصيانة، ويطلب زبائنك من موقعك.
                      </span>
                    </>
                  ) : (
                    <>
                      The shop, the workshop and the website{" "}
                      <span className="whitespace-nowrap italic text-[#D4626E] font-normal">in one system.</span>
                      <span className="text-xl sm:text-2xl lg:text-3xl leading-snug block mt-4 text-[#FAF6F0]/90">
                        Sell at the counter, take in repairs, and let customers order from your site.
                      </span>
                    </>
                  )}
                </h1>

                {/* Subtitle */}
                <p className="text-sm sm:text-lg text-[#E7D6C1]/85 leading-relaxed max-w-lg font-light">
                  {isAr
                    ? "تكتب الصنف مرة واحدة. بزر على الصنف يظهر على موقعك بصوره وسعره. وعندما تؤكد طلبًا من الموقع، تُخصم البضاعة من المخزن نفسه."
                    : "Enter a product once. A switch on it puts it on your website with its photos and price. When you confirm a website order, the goods come out of the same stock."}
                </p>

                {/* CTAs matching mockup - full width on mobile, inline on desktop */}
                <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 sm:gap-4 pt-2 w-full sm:w-auto">
                  <MizanMagnetic>
                    <Button
                      size="lg"
                      className="w-full sm:w-auto justify-center bg-[#651E2C] text-[#FAF6F0] hover:bg-[#521723] rounded-full px-7 py-3.5 text-sm sm:text-base font-medium shadow-lg hover:shadow-xl hover:scale-105 transition-all"
                      render={signedIn ? <button type="button" onClick={() => toPanel()} /> : <Link to="/signup" />}
                      nativeButton={signedIn}
                    >
                      <span>{signedIn ? (isAr ? "العودة إلى لوحتك" : "Back to your panel") : isAr ? `جرّب ${TRIAL_DAYS} يومًا مجانًا` : `Try it free for ${TRIAL_DAYS} days`}</span>
                      {isAr ? (
                        <ArrowLeft className="h-4 w-4 ms-2" />
                      ) : (
                        <ArrowRight className="h-4 w-4 ms-2" />
                      )}
                    </Button>
                  </MizanMagnetic>

                  <MizanMagnetic>
                    <a
                      href="#demo"
                      className="w-full sm:w-auto justify-center inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/5 hover:bg-white/10 px-6 py-3.5 text-sm sm:text-base font-medium text-[#FAF6F0] backdrop-blur-sm transition-all hover:border-white/30 text-center"
                    >
                      <ScanLine className="h-4 w-4 text-[#D4626E]" />
                      <span>{isAr ? "جرّب شاشة الكاشير" : "Try the till"}</span>
                    </a>
                  </MizanMagnetic>
                </div>

                <div className="pt-8 border-t border-white/10 grid grid-cols-2 gap-4">
                  <div className="space-y-1">
                    <div className="text-xl sm:text-2xl font-bold text-[#FAF6F0]">
                      {isAr ? `${TRIAL_DAYS} يومًا` : `${TRIAL_DAYS} days`}
                    </div>
                    <div className="text-xs text-[#E7D6C1]/75">{isAr ? "تجربة بدون بطاقة بنكية" : "to try it, no bank card"}</div>
                  </div>

                  <div className="space-y-1 border-s border-white/10 ps-4">
                    <div className="text-xl sm:text-2xl font-bold text-[#FAF6F0]">
                      {isAr ? `${firstPrice} ج.م` : `${firstPrice} EGP`}
                    </div>
                    <div className="text-xs text-[#E7D6C1]/75">
                      {isAr ? "في الشهر لأول باقة، والموقع ضمنها" : "a month for the first plan, website included"}
                    </div>
                  </div>
                </div>
              </motion.div>

              {/* Right Column (LTR) / Left Column (RTL): Dashboard Mockup Frame */}
              <motion.div
                initial={heroMockupFrom}
                animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, scale: 1 }}
                transition={{ duration: 0.7, delay: 0.1 }}
                className="lg:col-span-7"
              >
                <Suspense fallback={null}>
                  <MizanDashboardHeroMockup />
                </Suspense>
              </motion.div>
            </div>
          </div>
        </section>

        <section className="bg-[#F5EBDD] py-16 sm:py-24 border-b border-[#E6DCD2] overflow-x-clip">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 lg:gap-14 items-center">
              {/* Architectural Image with Burgundy Circular Disc */}
              <div className="lg:col-span-5 relative">
                <div className="relative mx-auto max-w-md lg:max-w-none">
                  {/* Overlapping Burgundy Architectural Disc Graphic */}
                  <div
                    className={`absolute -top-6 ${
                      isAr ? "-start-6" : "-end-6"
                    } w-36 h-36 sm:w-48 sm:h-48 rounded-full bg-[#651E2C] opacity-90 z-0 shadow-lg`}
                  />

                  <div className="relative z-10 rounded-2xl sm:rounded-3xl overflow-hidden border border-[#DECFC0] shadow-2xl bg-[#EFE4D6]">
                    <ProductScreen name="shop" className="block w-full h-auto" />
                  </div>
                  <p className="relative z-10 pt-3 text-xs text-[#55504D]">
                    {isAr ? "موقع محل تجريبي على ميزان." : "A sample shop's website on Mizan."}
                  </p>
                </div>
              </div>

              {/* Editorial Feature Story & 3 Pillars */}
              <div className="lg:col-span-7 space-y-6 text-start">
                <div className="flex items-center gap-3">
                  <span className="text-xs font-bold uppercase tracking-widest text-[#77716E]">
                    {isAr ? "موقع محلك" : "YOUR SHOP'S WEBSITE"}
                  </span>
                  <div className="h-px w-16 bg-[#DECFC0]" />
                </div>

                <h2
                  className={`text-3xl sm:text-4xl lg:text-5xl font-normal text-[#262321] tracking-tight leading-[1.2] ${
                    isAr ? "font-serif-ar" : "font-serif-en"
                  }`}
                >
                  {isAr ? (
                    <>
                      موقع بأصنافك وأسعارك،{" "}
                      <span className="text-[#651E2C] font-semibold">تجهّزه بنفسك بدون مبرمج.</span>
                    </>
                  ) : (
                    <>
                      A website with your products and prices,{" "}
                      <span className="italic text-[#651E2C]">set up by you, with no programmer.</span>
                    </>
                  )}
                </h2>

                <p className="text-sm sm:text-base text-[#55504D] leading-relaxed max-w-xl">
                  {isAr
                    ? "تجيب عن أسئلة قليلة عن محلك، فيتجهّز الموقع بأصنافك. تضغط على أي كلام أو صورة لتغيّرها، ثم تنشره على عنوان باسم محلك على allmizan.live."
                    : "Answer a few questions about your shop and the site is built with your products. Click any text or photo to change it, then publish it at an address with your shop's name on allmizan.live."}
                </p>

                {/* 3 Pillars List */}
                <div className="space-y-4 pt-2">
                  {/* Pillar 1 */}
                  <div className="flex items-start gap-4">
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-[#E7D6C1] text-[#651E2C] shadow-xs">
                      <ToggleRight className="h-5 w-5" />
                    </div>
                    <div>
                      <h3 className="text-base font-semibold text-[#262321]">
                        {isAr ? "زر واحد لكل صنف" : "One switch per product"}
                      </h3>
                      <p className="text-xs sm:text-sm text-[#77716E]">
                        {isAr
                          ? "تفتحه فيظهر الصنف على الموقع، وتغلقه فيختفي. ولكل صنف حتى 12 صورة."
                          : "Turn it on and the product is on the site; turn it off and it's gone. Each product takes up to 12 photos."}
                      </p>
                    </div>
                  </div>

                  {/* Pillar 2 */}
                  <div className="flex items-start gap-4">
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-[#E7D6C1] text-[#651E2C] shadow-xs">
                      <ShoppingBag className="h-5 w-5" />
                    </div>
                    <div>
                      <h3 className="text-base font-semibold text-[#262321]">
                        {isAr ? "الطلب يصل إلى ميزان" : "Orders arrive in Mizan"}
                      </h3>
                      <p className="text-xs sm:text-sm text-[#77716E]">
                        {isAr
                          ? "الزبون يكتب اسمه ورقمه ويدفع عند الاستلام. وتتابع الطلب من «جديد» إلى «مكتمل»."
                          : "The customer leaves a name and number and pays on delivery. You follow the order from “new” to “completed”."}
                      </p>
                    </div>
                  </div>

                  {/* Pillar 3 */}
                  <div className="flex items-start gap-4">
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-[#E7D6C1] text-[#651E2C] shadow-xs">
                      <Truck className="h-5 w-5" />
                    </div>
                    <div>
                      <h3 className="text-base font-semibold text-[#262321]">
                        {isAr ? "التوصيل بسعر كل منطقة" : "Delivery priced by area"}
                      </h3>
                      <p className="text-xs sm:text-sm text-[#77716E]">
                        {isAr
                          ? "تحدد السعر والمدة، فيعرف الزبون التكلفة وموعد الوصول قبل أن يطلب."
                          : "You set the price and the days, so customers see the cost and the arrival date before they order."}
                      </p>
                    </div>
                  </div>
                </div>

                <div className="pt-2">
                  <Button
                    size="default"
                    className="bg-[#651E2C] text-[#FAF6F0] hover:bg-[#521723] rounded-full px-6 py-2.5 text-xs font-semibold"
                    render={<Link to="/features" />}
                    nativeButton={false}
                  >
                    <span>{isAr ? "شاهد ما في الموقع" : "See what the website does"}</span>
                    {isAr ? <ArrowLeft className="h-3.5 w-3.5 ms-1.5" /> : <ArrowRight className="h-3.5 w-3.5 ms-1.5" />}
                  </Button>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="bg-[#FAF6F0] border-b border-[#E6DCD2]">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <Suspense fallback={null}>
              <MizanScrollStory />
            </Suspense>
          </div>
        </section>

        <section className="bg-[#FAF6F0] py-16 sm:py-24 border-b border-[#E6DCD2]">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 space-y-12">
            <div className="text-center max-w-2xl mx-auto space-y-3">
              <span className="text-xs font-bold uppercase tracking-widest text-[#B86B76]">
                {isAr ? "باقي الشغل" : "THE REST OF THE WORK"}
              </span>
              <h2
                className={`text-balance text-3xl sm:text-4xl lg:text-5xl font-normal text-[#262321] tracking-tight ${
                  isAr ? "font-serif-ar" : "font-serif-en"
                }`}
              >
                {isAr
                  ? "المخزون والموردون والحسابات في نفس المكان"
                  : "Stock, suppliers and accounts in the same place"}
              </h2>
              <p className="text-sm sm:text-base text-[#77716E] leading-relaxed">
                {isAr
                  ? "كل الأقسام المتاحة لنشاطك في كل الباقات. تضيف ما تحتاجه من شاشة «الوحدات»."
                  : "Every section open to your kind of shop is on every plan. Add the ones you need from the “Modules” screen."}
              </p>
            </div>

            {/* Interactive Module Tabs & Content */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
              {/* Module Selector List (5 Cols) */}
              <div className="lg:col-span-5 space-y-2">
                {sections.map((m, idx) => {
                  const Icon = m.icon;
                  const isSelected = activeModuleTab === idx;
                  return (
                    <button
                      key={m.id}
                      onClick={() => setActiveModuleTab(idx)}
                      className={`w-full text-start p-4 rounded-2xl border transition-all flex items-center justify-between ${
                        isSelected
                          ? "bg-[#FFFFFF] border-[#651E2C] shadow-md ring-1 ring-[#651E2C]"
                          : "bg-[#FFFFFF]/60 border-[#DECFC0] hover:bg-[#FFFFFF] hover:border-[#B86B76]"
                      }`}
                    >
                      <div className="flex items-center gap-3">
                        <div
                          className={`flex h-10 w-10 items-center justify-center rounded-xl transition-colors ${
                            isSelected
                              ? "bg-[#651E2C] text-[#FAF6F0]"
                              : "bg-[#EFE4D6] text-[#651E2C]"
                          }`}
                        >
                          <Icon className="h-5 w-5" />
                        </div>
                        <div>
                          <div className="text-sm font-semibold text-[#262321]">
                            {isAr ? m.titleAr : m.titleEn}
                          </div>
                          <div className="text-xs text-[#77716E]">
                            {isAr ? m.statsAr : m.statsEn}
                          </div>
                        </div>
                      </div>
                      {isAr ? (
                        <ArrowLeft
                          className={`h-4 w-4 transition-transform ${
                            isSelected ? "text-[#651E2C] translate-x-1" : "text-transparent"
                          }`}
                        />
                      ) : (
                        <ArrowRight
                          className={`h-4 w-4 transition-transform ${
                            isSelected ? "text-[#651E2C] translate-x-1" : "text-transparent"
                          }`}
                        />
                      )}
                    </button>
                  );
                })}
              </div>

              {/* Module Active Detail Frame (7 Cols) */}
              <div className="lg:col-span-7">
                <div className="rounded-3xl border border-[#DECFC0] bg-[#FFFFFF] p-6 sm:p-8 shadow-xl space-y-6">
                  <div className="flex items-center justify-between border-b border-[#E6DCD2] pb-4">
                    <div className="flex items-center gap-3">
                      <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#FAF0E4] text-[#651E2C]">
                        {(() => {
                          const ModIcon = sections[activeModuleTab].icon;
                          return <ModIcon className="h-6 w-6 text-[#651E2C]" />;
                        })()}
                      </div>
                      <div>
                        <h3 className="text-lg sm:text-xl font-bold text-[#262321]">
                          {isAr
                            ? sections[activeModuleTab].titleAr
                            : sections[activeModuleTab].titleEn}
                        </h3>
                        <span className="text-xs text-[#27835C] font-semibold bg-[#27835C]/10 px-2.5 py-0.5 rounded-full inline-block mt-1">
                          {isAr ? "في كل الباقات" : "On every plan"}
                        </span>
                      </div>
                    </div>

                    <Link
                      to="/features"
                      className="hidden sm:inline-flex items-center gap-1 text-xs font-semibold text-[#651E2C] hover:underline"
                    >
                      <span>{isAr ? "كل المميزات" : "All features"}</span>
                      {isAr ? <ArrowLeft className="h-3.5 w-3.5" /> : <ArrowRight className="h-3.5 w-3.5" />}
                    </Link>
                  </div>

                  <p className="text-sm sm:text-base text-[#55504D] leading-relaxed">
                    {isAr
                      ? sections[activeModuleTab].descAr
                      : sections[activeModuleTab].descEn}
                  </p>

                  <div className="rounded-2xl border border-[#DECFC0] bg-[#FAF6F0] p-4 space-y-3">
                    <div className="text-xs font-bold uppercase tracking-wider text-[#77716E]">
                      {isAr ? "مع كل الأقسام" : "With every section"}
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-[#262321]">
                      <div className="flex items-start gap-2">
                        <Check className="h-4 w-4 text-[#27835C] shrink-0" />
                        <span>{isAr ? "بيانات محلك معزولة عن أي محل آخر" : "Your shop's data is kept apart from every other shop's"}</span>
                      </div>
                      <div className="flex items-start gap-2">
                        <Check className="h-4 w-4 text-[#27835C] shrink-0" />
                        <span>{isAr ? "تنزّل أصنافك ومبيعاتك وعملاءك إكسل في أي وقت" : "Download your products, sales and customers to Excel at any time"}</span>
                      </div>
                      <div className="flex items-start gap-2">
                        <Check className="h-4 w-4 text-[#27835C] shrink-0" />
                        <span>{isAr ? "العمليات المهمة مسجلة باسم من نفّذها" : "Important actions are recorded with who did them"}</span>
                      </div>
                      <div className="flex items-start gap-2">
                        <Check className="h-4 w-4 text-[#27835C] shrink-0" />
                        <span>{isAr ? "نسخة احتياطية كل يوم" : "A backup every day"}</span>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section id="demo" className="bg-[#F5EBDD] py-16 sm:py-24 border-b border-[#E6DCD2]">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 space-y-6">
            <div className="max-w-2xl text-start space-y-2">
              <span className="text-xs font-bold uppercase tracking-widest text-[#651E2C]">
                {isAr ? "جرّب بنفسك" : "TRY IT YOURSELF"}
              </span>
              <h2
                className={`text-2xl sm:text-3xl lg:text-4xl font-normal text-[#262321] tracking-tight ${
                  isAr ? "font-serif-ar" : "font-serif-en"
                }`}
              >
                {isAr ? "جرّب شاشة الكاشير من هنا" : "Try the till right here"}
              </h2>
              <p className="text-xs sm:text-sm text-[#77716E]">
                {isAr
                  ? "اضغط «مسح باركود» لإضافة صنف، وغيّر الكمية، ثم أصدر الفاتورة. هذا نموذج للتجربة، والأصناف والأسعار ليست حقيقية."
                  : "Press “Scan a barcode” to add an item, change the quantity, then issue the invoice. This is a demo: the products and prices aren't real."}
              </p>
            </div>

            {/* The Working Interactive POS Demo */}
            <Suspense fallback={null}>
              <TillDemo />
            </Suspense>
          </div>
        </section>

        <section className="bg-[#FAF6F0] py-16 sm:py-24 border-b border-[#E6DCD2]">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 space-y-10">
            <div className="text-center max-w-2xl mx-auto space-y-3">
              <span className="text-xs font-bold uppercase tracking-widest text-[#B86B76]">
                {isAr ? "الأسعار" : "PRICES"}
              </span>
              <h2
                className={`text-balance text-3xl sm:text-4xl lg:text-5xl font-normal text-[#262321] tracking-tight ${
                  isAr ? "font-serif-ar" : "font-serif-en"
                }`}
              >
                {isAr
                  ? "الموقع ضمن سعر الباقة"
                  : "The website is part of the price"}
              </h2>
              <p className="text-sm sm:text-base text-[#77716E]">
                {isAr
                  ? `ابدأ بتجربة ${TRIAL_DAYS} يومًا بدون بطاقة بنكية. بعدها تدفع شهرًا أو سنة مقدمًا، ولا يتجدد شيء تلقائيًا.`
                  : `Start with a ${TRIAL_DAYS}-day trial, no bank card. After that you pay for a month or a year in advance, and nothing renews by itself.`}
              </p>
              <p className="text-xs sm:text-sm text-[#77716E]">
                <span className="font-semibold text-[#262321]">{isAr ? ALL_ACTIVITIES.ar : ALL_ACTIVITIES.en}.</span>{" "}
                {isAr ? TRIAL_SUMMARY.ar : TRIAL_SUMMARY.en}
              </p>

              {/* Monthly / Annual Honest Switcher */}
              <div className="pt-2 flex justify-center">
                <div className="inline-flex items-center rounded-full border border-[#DECFC0] bg-[#FAF0E4] p-1 text-xs">
                  <button
                    onClick={() => setBillingCycle("monthly")}
                    className={`rounded-full px-4 py-1.5 font-medium transition-colors ${
                      billingCycle === "monthly"
                        ? "bg-[#651E2C] text-[#FAF6F0] shadow-xs"
                        : "text-[#55504D] hover:text-[#262321]"
                    }`}
                  >
                    {isAr ? "شهري" : "Monthly"}
                  </button>
                  <button
                    onClick={() => setBillingCycle("annual")}
                    className={`rounded-full px-4 py-1.5 font-medium transition-colors flex items-center gap-1.5 ${
                      billingCycle === "annual"
                        ? "bg-[#651E2C] text-[#FAF6F0] shadow-xs"
                        : "text-[#55504D] hover:text-[#262321]"
                    }`}
                  >
                    <span>{isAr ? `سنوي: 12 شهرًا بسعر ${ANNUAL_MONTHS}` : `Yearly: 12 months for the price of ${ANNUAL_MONTHS}`}</span>
                  </button>
                </div>
              </div>
            </div>

            {/* 3 Pricing Cards */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6 items-stretch">
              {pricingPlans.map((plan) => {
                const isAnnual = billingCycle === "annual";
                // The amount paid at once, in full; null is a plan sold by agreement.
                const price = isAnnual ? plan.price_annual_egp : plan.price_egp;
                const byAgreement = price == null;

                return (
                  <div
                    key={plan.id}
                    className={`relative flex flex-col justify-between rounded-3xl border p-6 sm:p-8 bg-[#FFFFFF] transition-all hover:shadow-xl ${
                      plan.popular
                        ? "border-[#651E2C] shadow-lg ring-1 ring-[#651E2C]"
                        : "border-[#DECFC0] shadow-sm"
                    }`}
                  >
                    {/* Centered Popular Badge */}
                    {plan.popular && (
                      <div className="absolute -top-3.5 left-1/2 -translate-x-1/2 z-10">
                        <span className="rounded-full bg-[#651E2C] text-[#FAF6F0] px-4 py-1 text-xs font-semibold shadow-md">
                          {isAr ? "نرشّحها" : "Recommended"}
                        </span>
                      </div>
                    )}

                    <div className="space-y-4">
                      <div>
                        <h3 className="font-bold text-lg text-[#262321]">
                          {isAr ? plan.name.split("(")[0].trim() : plan.en.name}
                        </h3>
                        <p className="text-xs text-[#77716E] mt-1 min-h-[32px]">
                          {isAr ? plan.tagline : plan.en.tagline}
                        </p>
                      </div>

                      {/* Price Figure */}
                      <div className="border-t border-[#E6DCD2] pt-4">
                        <div className="flex items-baseline gap-1">
                          <span className="text-3xl sm:text-4xl font-bold font-mono text-[#262321]">
                            {byAgreement ? (isAr ? "كلّمنا" : "Contact us") : price.toLocaleString("en-US")}
                          </span>
                          {!byAgreement && (
                            <span className="text-xs font-medium text-[#77716E]">
                              {isAnnual ? (isAr ? "ج.م / سنة" : "EGP / year") : isAr ? "ج.م / شهر" : "EGP / month"}
                            </span>
                          )}
                        </div>
                        <div className="text-xs text-[#77716E] mt-1">
                          {byAgreement
                            ? isAr
                              ? "السعر بالاتفاق حسب احتياجك"
                              : "Priced by agreement, for what you need"
                            : isAnnual
                            ? isAr
                              ? `سنة كاملة بسعر ${ANNUAL_MONTHS} أشهر`
                              : `A full year for the price of ${ANNUAL_MONTHS} months`
                            : isAr
                            ? "تدفع كل شهر مقدمًا"
                            : "Paid month by month, in advance"}
                        </div>
                      </div>

                      {/* Features */}
                      <div className="border-t border-[#E6DCD2] pt-4 space-y-2">
                        <div className="text-xs font-bold text-[#262321]">
                          {isAr ? "في الباقة:" : "In the plan:"}
                        </div>
                        <ul className="space-y-2 text-xs text-[#55504D]">
                          {(isAr ? plan.features : plan.en.features).map((feat, fIdx) => (
                            <li key={fIdx} className="flex items-start gap-2">
                              <Check className="h-4 w-4 text-[#27835C] shrink-0 mt-0.5" />
                              <span>{feat}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>

                    <div className="pt-6 border-t border-[#E6DCD2] mt-6">
                      <Button
                        className={`w-full min-h-[44px] rounded-full text-xs font-semibold ${
                          plan.popular
                            ? "bg-[#651E2C] text-[#FAF6F0] hover:bg-[#521723]"
                            : "bg-[#EFE4D6] text-[#262321] hover:bg-[#E7D6C1]"
                        }`}
                        render={
                          signedIn && !byAgreement ? (
                            <button type="button" onClick={() => toPanel(`/?plan=${plan.id}`)} />
                          ) : (
                            <Link to={byAgreement ? "/contact" : "/signup"} />
                          )
                        }
                        nativeButton={signedIn && !byAgreement}
                      >
                        {byAgreement
                          ? isAr
                            ? "تواصل معنا"
                            : "Contact us"
                          : signedIn
                          ? isAr
                            ? "اختر الباقة من لوحتك"
                            : "Choose it in your panel"
                          : isAr
                          ? `جرّب ${TRIAL_DAYS} يومًا مجانًا`
                          : `Try it free for ${TRIAL_DAYS} days`}
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
            <div className="mx-auto max-w-3xl space-y-2 text-center text-sm leading-relaxed text-[#77716E]">
              <p>
                <span className="font-semibold text-[#262321]">{isAr ? SETUP.price.ar : SETUP.price.en}</span>
                {SETUP.offer && ` ${isAr ? SETUP.offer.ar : SETUP.offer.en}`}
              </p>
              <p>{isAr ? HOW_TO_PAY.ar : HOW_TO_PAY.en}</p>
            </div>
          </div>
        </section>

        <section className="bg-[#F5EBDD] py-16 sm:py-20 border-b border-[#E6DCD2]">
          <div className="mx-auto max-w-4xl px-4 sm:px-6 lg:px-8 space-y-8">
            <div id="not-yet" className="text-start space-y-2 scroll-mt-24">
              <h2
                className={`text-2xl sm:text-3xl lg:text-4xl font-normal text-[#262321] tracking-tight ${
                  isAr ? "font-serif-ar" : "font-serif-en"
                }`}
              >
                {isAr ? "ما لا يفعله ميزان الآن" : "What Mizan doesn't do yet"}
              </h2>
              <p className="text-sm sm:text-base text-[#55504D] leading-relaxed">
                {isAr
                  ? "اقرأ هذه القائمة قبل أن تشترك. لو فيها شيء لا يستغني عنه محلك، اسألنا أولًا."
                  : "Read this list before you subscribe. If your shop can't do without something on it, ask us first."}
              </p>
            </div>

            <dl className="divide-y divide-[#DECFC0] border-y border-[#DECFC0]">
              {NOT_YET.map((item) => (
                <div key={item.id} className="py-4 space-y-1">
                  <dt className="text-sm sm:text-base font-semibold text-[#262321]">{isAr ? item.titleAr : item.titleEn}</dt>
                  <dd className="text-xs sm:text-sm leading-relaxed text-[#55504D]">
                    {isAr ? item.textAr : item.textEn}
                    {item.link && (
                      <>
                        {" "}
                        <a href={item.link.href} target="_blank" rel="noopener noreferrer" className="font-semibold text-[#651E2C] underline">
                          {isAr ? item.link.ar : item.link.en}
                        </a>
                      </>
                    )}
                  </dd>
                </div>
              ))}
            </dl>

            <div className="text-start space-y-2 pt-8">
              <span className="text-xs font-bold uppercase tracking-widest text-[#B86B76]">
                {isAr ? "الأسئلة" : "QUESTIONS"}
              </span>
              <h2
                className={`text-2xl sm:text-3xl lg:text-4xl font-normal text-[#262321] tracking-tight ${
                  isAr ? "font-serif-ar" : "font-serif-en"
                }`}
              >
                {isAr ? "أسئلة قبل أن تبدأ" : "Before you start"}
              </h2>
            </div>

            <div className="divide-y divide-[#DECFC0] border-y border-[#DECFC0]">
              {HOME_FAQS.map((faq, idx) => {
                const isOpen = openFaqIndex === idx;
                return (
                  <div key={idx} className="py-4">
                    <button
                      onClick={() => toggleFaq(idx)}
                      className="w-full flex items-center justify-between text-start gap-4 min-h-[44px] text-sm sm:text-base font-semibold text-[#262321] hover:text-[#651E2C] transition-colors"
                      aria-expanded={isOpen}
                      aria-controls={`home-faq-${idx}`}
                    >
                      <span>{isAr ? faq.qAr : faq.qEn}</span>
                      <ChevronDown
                        className={`h-4 w-4 text-[#77716E] shrink-0 transition-transform duration-200 ${
                          isOpen ? "rotate-180 text-[#651E2C]" : ""
                        }`}
                      />
                    </button>
                    {/* In the page even when closed: the answers are the FAQ structured data's text. */}
                    <div id={`home-faq-${idx}`} hidden={!isOpen} className="pt-2 text-xs sm:text-sm leading-relaxed text-[#55504D]">
                      {isAr ? faq.aAr : faq.aEn}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        <section className="bg-[#35151D] text-[#FAF6F0] py-16 sm:py-24 text-center">
          <div className="mx-auto max-w-4xl px-4 sm:px-6 lg:px-8 space-y-5">
            <span className="text-xs font-bold uppercase tracking-widest text-[#D4626E]">
              {isAr ? `${TRIAL_DAYS} يومًا مجانًا` : `${TRIAL_DAYS} DAYS FREE`}
            </span>

            <h2
              className={`text-3xl sm:text-4xl lg:text-5xl font-normal text-[#FAF6F0] tracking-tight leading-tight ${
                isAr ? "font-serif-ar" : "font-serif-en"
              }`}
            >
              {isAr
                ? "جرّبه على أصنافك أنت."
                : "Try it on your own products."}
            </h2>

            <p className="text-xs sm:text-sm text-[#E7D6C1]/80 max-w-lg mx-auto">
              {isAr
                ? "ارفع ملف الأصناف، وافتح وردية، وانشر موقعك. ولو توقفت عند خطوة، كلّمنا على واتساب."
                : "Upload your product file, open a shift and publish your site. If you get stuck on a step, message us on WhatsApp."}
            </p>

            <div className="pt-4 flex justify-center">
              <Button
                size="lg"
                className="bg-[#651E2C] text-[#FAF6F0] hover:bg-[#521723] rounded-full px-8 py-4 text-sm font-semibold shadow-xl hover:scale-105 transition-all"
                render={signedIn ? <button type="button" onClick={() => toPanel()} /> : <Link to="/signup" />}
                nativeButton={signedIn}
              >
                <span>{signedIn ? (isAr ? "العودة إلى لوحتك" : "Back to your panel") : isAr ? "ابدأ التجربة المجانية" : "Start the free trial"}</span>
                {isAr ? <ArrowLeft className="h-4 w-4 ms-2" /> : <ArrowRight className="h-4 w-4 ms-2" />}
              </Button>
            </div>
          </div>
        </section>
      </div>
    </MarketingLayout>
  );
}
