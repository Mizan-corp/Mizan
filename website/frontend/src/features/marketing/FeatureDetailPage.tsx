import { Link } from "@app/seo/LocaleLink";
import { motion, useReducedMotion } from "motion/react";
import { MizanMagnetic } from "@/components/motion/MizanMagnetic";
import { ArrowRight, ArrowLeft, FileSpreadsheet, ListChecks, ShoppingCart } from "lucide-react";
import { MarketingLayout } from "./MarketingLayout";
import { Button } from "@/components/kit/button";
import { useTranslation } from "@/i18n";
import { assetUrl } from "@/lib/utils";
import { TRIAL_DAYS } from "@/lib/plans";
import { ProductScreen, SAMPLE_NOTE } from "./components/ProductScreen";

export default function FeatureDetailPage() {
  const { locale } = useTranslation();
  const isAr = locale === "ar";
  const shouldReduceMotion = useReducedMotion();

  const steps = [
    {
      step: 1,
      icon: FileSpreadsheet,
      titleAr: "تدخل أصنافك",
      titleEn: "Get your products in",
      descAr: "ترفعها من إكسل أو تكتبها، بباركود واحد أو أكثر، وتحدد الكمية التي تريد عندها التنبيه.",
      descEn: "Upload them from Excel or type them in, with one barcode or several, and set the quantity that should warn you.",
    },
    {
      step: 2,
      icon: ShoppingCart,
      titleAr: "تبيع، فينزل الرصيد",
      titleEn: "Sell, and the stock follows",
      descAr: "فاتورة الكاشير تخصم من مخزن الفرع، والمرتجع يرجّع البضاعة، وطلب الموقع يخصم عندما تؤكده.",
      descEn: "A sale takes from the branch's stock, a return puts it back, and a website order takes from it when you confirm.",
    },
    {
      step: 3,
      icon: ListChecks,
      titleAr: "تطلب ما نقص",
      titleEn: "Reorder what's low",
      descAr: "الصنف الذي وصل إلى حده يظهر في النواقص، ومنها تعمل أمر الشراء للمورد.",
      descEn: "A product that reaches its level shows up as low, and from there you make the supplier's purchase order.",
    },
  ];

  const ArrowIcon = isAr ? ArrowLeft : ArrowRight;

  return (
    <MarketingLayout>
      <div className="py-12 sm:py-20 bg-[#FAF6F0] text-[#262321] transition-colors">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 space-y-20">
          
          {/* 1. Hero Section */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
            {/* Right/Start Column: Text Content */}
            <div className="lg:col-span-7 space-y-6 text-start">
              <div className="inline-flex items-center gap-2 rounded-full border border-[#E7D6C1] bg-white px-3.5 py-1 text-xs font-semibold text-[#651E2C] shadow-xs">
                <span className="size-2 rounded-full bg-[#651E2C]" />
                <span>{isAr ? "الأصناف والمخزون" : "Products and stock"}</span>
              </div>

              <h1 className="font-display text-4xl sm:text-5xl lg:text-6xl font-normal text-[#262321] leading-[1.35]">
                {isAr ? (
                  <>
                    كم عندك من كل صنف، <br />
                    <span className="text-[#651E2C]">وأين ذهب.</span>
                  </>
                ) : (
                  <>
                    How many you have, <br />
                    <span className="italic text-[#651E2C]">and where they went.</span>
                  </>
                )}
              </h1>

              <p className="max-w-xl text-base sm:text-lg text-[#77716E] font-body leading-relaxed">
                {isAr
                  ? "رصيد كل صنف في كل فرع، وكل بيع أو مرتجع أو تحويل أو تالف مكتوب عليه بتاريخه. وتعرف قيمة بضاعتك بالتكلفة وبسعر البيع."
                  : "What you have of each product in each branch, with every sale, return, transfer and damaged piece on record with its date. You also see what your goods are worth, at cost and at the selling price."}
              </p>

              <div className="pt-2 flex flex-wrap items-center gap-4">
                <MizanMagnetic>
                  <Button
                    nativeButton={false}
                    render={<Link to="/signup" />}
                    size="lg"
                    className="rounded-xl bg-[#651E2C] px-7 py-3.5 text-xs font-bold text-white shadow-md hover:bg-[#521723] transition-all"
                  >
                    <span>{isAr ? "ابدأ التجربة المجانية" : "Start the free trial"}</span>
                    <ArrowIcon className="size-4 ms-2" />
                  </Button>
                </MizanMagnetic>

                <MizanMagnetic>
                  <Button
                    nativeButton={false}
                    render={<Link to="/demo" />}
                    variant="outline"
                    size="lg"
                    className="rounded-xl border-[#E7D6C1] bg-white px-7 py-3.5 text-xs font-bold text-[#262321] hover:bg-[#FAF6F0] transition-all shadow-xs"
                  >
                    <span>{isAr ? "شاهد شاشات ميزان" : "See Mizan's screens"}</span>
                  </Button>
                </MizanMagnetic>
              </div>
            </div>

            {/* Left/End Column: Arched Architectural Photo */}
            <div className="lg:col-span-5 flex justify-center lg:justify-end">
              <div className="relative w-full max-w-md aspect-[4/5] rounded-t-[140px] rounded-b-3xl overflow-hidden border border-[#E7D6C1] shadow-2xl bg-[#FAF6F0] p-1.5">
                <div className="w-full h-full rounded-t-[136px] rounded-b-[22px] overflow-hidden relative">
                  <img
                    src={assetUrl("assets/marketing/feature-detail-arch.webp")}
                    alt=""
                    width={156}
                    height={320}
                    decoding="async"
                    className="w-full h-full object-cover hover:scale-105 transition-transform duration-700"
                  />
                  <div className="absolute inset-0 bg-gradient-to-t from-[#35151D]/60 via-transparent to-transparent" />
                  <div className="absolute bottom-6 start-6 end-6 text-white text-start">
                    <span className="text-[11px] font-bold text-[#E7D6C1] uppercase tracking-wider block">
                      {isAr ? "المخزون" : "Stock"}
                    </span>
                    <span className="font-display text-lg font-normal text-white">
                      {isAr ? "رصيد كل صنف في كل مخزن" : "Every item's stock in every warehouse"}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* 2. Interactive Central Feature Data Mockup Card */}
          <motion.div
            initial={shouldReduceMotion ? false : { opacity: 0, y: 30 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ duration: 0.6 }}
            className="rounded-3xl border border-[#E7D6C1] bg-white p-6 sm:p-8 shadow-xl space-y-6"
          >
            <div className="rounded-2xl overflow-hidden border border-[#E7D6C1]">
              <ProductScreen name="stock" className="block w-full h-auto" />
            </div>
            <p className="text-xs text-[#77716E]">{isAr ? SAMPLE_NOTE.ar : `${SAMPLE_NOTE.en} This screen is still in Arabic.`}</p>
          </motion.div>

          {/* 3. How it works */}
          <div className="space-y-12 text-center">
            <div className="space-y-3">
              <h2 className="font-display text-3xl sm:text-4xl font-normal text-[#262321]">
                {isAr ? "من الملف إلى أمر الشراء" : "From your file to the next purchase order"}
              </h2>
              <p className="mx-auto max-w-xl text-xs sm:text-sm text-[#77716E]">
                {isAr
                  ? "ثلاث خطوات، ويمكنك أن تتراجع عن الاستيراد كله لو الملف خطأ."
                  : "Three steps, and you can undo the whole import if the file was wrong."}
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
              {steps.map((st) => {
                const Icon = st.icon;
                return (
                  <motion.div
                    key={st.step}
                    initial={shouldReduceMotion ? false : { opacity: 0, y: 20 }}
                    whileInView={{ opacity: 1, y: 0 }}
                    viewport={{ once: true }}
                    transition={{ duration: 0.5, delay: st.step * 0.1 }}
                    className="flex flex-col items-center text-center space-y-4 rounded-3xl border border-[#E7D6C1] bg-white/60 p-8 shadow-xs hover:bg-white hover:shadow-md transition-all"
                  >
                    {/* Circular Rose Badge with Burgundy Icon */}
                    <div className="flex size-16 items-center justify-center rounded-full bg-[#F5EBDD] border border-[#E7D6C1] text-[#651E2C] shadow-xs">
                      <Icon className="size-7" />
                    </div>

                    <h3 className="font-display text-xl font-normal text-[#262321]">
                      {isAr ? st.titleAr : st.titleEn}
                    </h3>

                    <p className="text-xs text-[#77716E] leading-relaxed max-w-xs">
                      {isAr ? st.descAr : st.descEn}
                    </p>
                  </motion.div>
                );
              })}
            </div>
          </div>

          {/* 4. Bottom Deep Merlot CTA Banner */}
          <div className="relative rounded-3xl bg-[#35151D] p-8 sm:p-12 text-center text-white overflow-hidden shadow-2xl border border-white/10 hero-concentric-arcs">
            <div className="relative z-10 mx-auto max-w-2xl space-y-6">
              <span className="text-xs uppercase tracking-widest text-[#B86B76] font-bold">
                {isAr ? `${TRIAL_DAYS} يومًا مجانًا` : `${TRIAL_DAYS} days free`}
              </span>
              <h2 className="font-display text-3xl sm:text-4xl font-normal text-white">
                {isAr ? "ارفع أصنافك وشاهد رصيدك." : "Upload your products and see your stock."}
              </h2>
              <p className="text-xs sm:text-sm text-[#E7D6C1] leading-relaxed">
                {isAr
                  ? "التجربة بدون بطاقة بنكية، وتنزّل أصنافك إكسل في أي وقت."
                  : "No bank card for the trial, and you can download your products to Excel at any time."}
              </p>
              <div className="pt-2 flex flex-wrap justify-center gap-4">
                <Button
                  nativeButton={false}
                  render={<Link to="/signup" />}
                  size="lg"
                  className="rounded-xl bg-[#651E2C] px-8 py-3.5 text-xs font-bold text-white shadow-md hover:bg-[#521723]"
                >
                  <span>{isAr ? "جرّبه الآن" : "Try it now"}</span>
                  <ArrowIcon className="size-4 ms-2" />
                </Button>
                <Button
                  nativeButton={false}
                  render={<Link to="/pricing" />}
                  variant="outline"
                  size="lg"
                  className="rounded-xl border-white/20 bg-white/10 px-8 py-3.5 text-xs font-bold text-white hover:bg-white/20 backdrop-blur-xs"
                >
                  <span>{isAr ? "شاهد الأسعار" : "See the prices"}</span>
                </Button>
              </div>
            </div>
          </div>

        </div>
      </div>
    </MarketingLayout>
  );
}
