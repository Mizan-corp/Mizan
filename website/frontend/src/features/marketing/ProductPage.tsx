import { lazy, Suspense, useState } from "react";
import { Link } from "@app/seo/LocaleLink";
import {
  Database,
  Printer,
  Users,
  Layers,
  ArrowRight,
  ArrowLeft,
} from "lucide-react";
import { Button } from "@/components/kit/button";
import { MarketingLayout } from "./MarketingLayout";

// A separate chunk and Suspense boundary: hydrated on its own, after the page (ADR-016).
const MizanModularArchitectureShowcase = lazy(() =>
  import("./components/MizanModularArchitectureShowcase").then((m) => ({ default: m.MizanModularArchitectureShowcase })),
);
import { MizanMagnetic } from "@/components/motion/MizanMagnetic";
import { useTranslation } from "@/i18n";
import { TRIAL_DAYS } from "@/lib/plans";
import { ProductScreen, SAMPLE_NOTE } from "./components/ProductScreen";

export default function ProductPage() {
  const { locale } = useTranslation();
  const isAr = locale === "ar";
  const [activeWorkflowStep, setActiveWorkflowStep] = useState<number>(0);

  const workflowSteps = [
    {
      titleAr: "الصنف",
      titleEn: "The product",
      descAr: "تكتبه مرة واحدة: الاسم والسعر والصور والمواصفات. ومنه يقرأ الكاشير والموقع.",
      descEn: "You enter it once: name, price, photos and specs. The till and the website both read it from there.",
      badgeAr: "المخزون",
      badgeEn: "Stock",
    },
    {
      titleAr: "البيع",
      titleEn: "The sale",
      descAr: "من الكاشير أو من الموقع. الأولى تخصم من المخزن مع الفاتورة، والثانية عندما تؤكد الطلب.",
      descEn: "At the till or on the website. The till takes from your stock with the invoice; a website order does when you confirm it.",
      badgeAr: "الكاشير والموقع",
      badgeEn: "Till and website",
    },
    {
      titleAr: "الفلوس",
      titleEn: "The money",
      descAr: "كل مبلغ مسجل بطريقة دفعه. الكاش في الدرج، والآجل على حساب العميل.",
      descEn: "Every amount is recorded by how it was paid. Cash goes in the drawer, and credit goes on the customer's account.",
      badgeAr: "الوردية",
      badgeEn: "Shift",
    },
    {
      titleAr: "آخر اليوم",
      titleEn: "The end of the day",
      descAr: "تعدّ الدرج وتعرف الفرق. وكل ليلة ملخص بمبيعات الكاشير والنواقص داخل ميزان.",
      descEn: "Count the drawer and see the difference. Each night, a summary of till sales and low stock is waiting inside Mizan.",
      badgeAr: "الملخص",
      badgeEn: "Summary",
    },
  ];

  return (
    <MarketingLayout>
      <div className="py-12 sm:py-20 space-y-16 sm:space-y-24 bg-[#FAF6F0] text-[#262321]">
        {/* 1. Hero Header */}
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 text-center space-y-6">
          <div className="inline-flex items-center gap-2 rounded-full border border-[#DECFC0] bg-[#FAF0E4] px-4 py-1.5 text-xs font-semibold text-[#651E2C]">
            <Layers className="h-3.5 w-3.5" />
            <span>{isAr ? "كيف يعمل ميزان" : "How Mizan works"}</span>
          </div>

          <h1
            className={`text-4xl sm:text-5xl lg:text-6xl font-normal text-[#262321] tracking-tight max-w-4xl mx-auto leading-tight ${
              isAr ? "font-serif-ar" : "font-serif-en"
            }`}
          >
            {isAr
              ? "صنف واحد، يقرؤه الكاشير والموقع"
              : "One product list for the till and the website"}
          </h1>

          <p className="max-w-2xl mx-auto text-sm sm:text-base text-[#77716E] leading-relaxed">
            {isAr
              ? "تغيّر السعر مرة، فيتغيّر على الكاشير وعلى الموقع. وتبيع آخر قطعة في المحل، فلا يطلبها زبون من الموقع إلا لو سمحت بذلك."
              : "Change a price once and it changes at the till and on the site. Sell the last piece in the shop, and nobody can order it online unless you allow it."}
          </p>

          <div className="pt-6 max-w-5xl mx-auto space-y-3">
            <div className="rounded-3xl border border-[#DECFC0] bg-[#FFFFFF] shadow-xl overflow-hidden">
              <ProductScreen name="products" eager className="block w-full h-auto" />
            </div>
            <p className="text-xs text-[#77716E]">{isAr ? SAMPLE_NOTE.ar : SAMPLE_NOTE.en}</p>
          </div>

          {/* Interactive Ecosystem Canvas */}
          <div className="pt-10 max-w-6xl mx-auto">
            <Suspense fallback={null}>
              <MizanModularArchitectureShowcase />
            </Suspense>
          </div>
        </div>

        {/* 2. Visual Architecture Layers */}
        <div className="mx-auto max-w-5xl px-4 sm:px-6 lg:px-8">
          <div className="rounded-3xl border border-[#DECFC0] bg-[#FFFFFF] p-6 sm:p-10 shadow-xl space-y-8">
            <div className="text-center space-y-1">
              <h2
                className={`text-2xl sm:text-3xl font-semibold text-[#262321] ${
                  isAr ? "font-serif-ar" : "font-serif-en"
                }`}
              >
                {isAr
                  ? "أسئلة يسألها صاحب المحل أولًا"
                  : "What shop owners ask first"}
              </h2>
              <p className="text-xs sm:text-sm text-[#77716E]">
                {isAr
                  ? "البيانات، والموظفون، والأجهزة"
                  : "Your data, your staff and your hardware"}
              </p>
            </div>

            <div className="space-y-4">
              {/* Layer 1: Core System */}
              <div className="rounded-2xl border border-[#DECFC0] bg-[#FAF0E4]/60 p-5 sm:p-6 space-y-2">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className="p-2.5 rounded-xl bg-[#651E2C] text-[#FAF6F0]">
                      <Database className="h-5 w-5" />
                    </div>
                    <span className="font-bold text-sm sm:text-base text-[#262321]">
                      {isAr
                        ? "بياناتك"
                        : "Your data"}
                    </span>
                  </div>
                  <span className="text-[11px] font-semibold text-[#651E2C] bg-[#651E2C]/10 px-2.5 py-0.5 rounded-full">
                    {isAr ? "في كل الباقات" : "On every plan"}
                  </span>
                </div>
                <p className="text-xs sm:text-sm text-[#55504D] leading-relaxed">
                  {isAr
                    ? "معزولة عن أي محل آخر، ونسخة احتياطية كل يوم. تنزّل الأصناف والمبيعات والمخزون والعملاء والموردين والمصروفات والمشتريات إكسل في أي وقت، حتى بعد انتهاء الاشتراك."
                    : "Kept apart from every other shop's, with a backup every day. Download products, sales, stock, customers, suppliers, expenses and purchases to Excel at any time, even after your subscription ends."}
                </p>
              </div>

              {/* Layer 2: Modular Applications */}
              <div className="rounded-2xl border border-[#DECFC0] bg-[#FAF6F0] p-5 sm:p-6 space-y-2">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className="p-2.5 rounded-xl bg-[#8A293B] text-[#FAF6F0]">
                      <Users className="h-5 w-5" />
                    </div>
                    <span className="font-bold text-sm sm:text-base text-[#262321]">
                      {isAr
                        ? "موظفوك"
                        : "Your staff"}
                    </span>
                  </div>
                  <span className="text-[11px] font-semibold text-[#27835C] bg-[#27835C]/10 px-2.5 py-0.5 rounded-full">
                    {isAr ? "أنت تحدد" : "You decide"}
                  </span>
                </div>
                <p className="text-xs sm:text-sm text-[#55504D] leading-relaxed">
                  {isAr
                    ? "كل واحد يرى شغله فقط، وعلى فروعه. تحدد من يلغي فاتورة ومن يعمل مرتجعًا ومن يرى المرتبات. والكاشير لا يرى سعر الشراء."
                    : "Everyone sees only their own work, in their own branches. You decide who can cancel an invoice, take a return or see salaries. Cashiers don't see what you paid for a product."}
                </p>
              </div>

              {/* Layer 3: Integration & Extensibility */}
              <div className="rounded-2xl border border-[#DECFC0] bg-[#FAF0E4]/60 p-5 sm:p-6 space-y-2">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className="p-2.5 rounded-xl bg-[#35151D] text-[#FAF6F0]">
                      <Printer className="h-5 w-5" />
                    </div>
                    <span className="font-bold text-sm sm:text-base text-[#262321]">
                      {isAr
                        ? "أجهزتك"
                        : "Your hardware"}
                    </span>
                  </div>
                  <span className="text-[11px] font-semibold text-[#C58A35] bg-[#C58A35]/10 px-2.5 py-0.5 rounded-full">
                    {isAr ? "ما عندك يكفي" : "What you have is enough"}
                  </span>
                </div>
                <p className="text-xs sm:text-sm text-[#55504D] leading-relaxed">
                  {isAr
                    ? "متصفح على أي كمبيوتر، وقارئ باركود يكتب مثل لوحة المفاتيح، وأي طابعة معرّفة على جهازك. إيصال الكاشير بتصميم لورق 80 أو 58 مم."
                    : "A browser on any computer, a barcode scanner that types like a keyboard, and any printer installed on your computer. The till's receipt is laid out for 80 or 58 mm paper."}
                </p>
              </div>
            </div>
          </div>
        </div>

        {/* 3. Real-Time Workflow Trace */}
        <div className="mx-auto max-w-5xl px-4 sm:px-6 lg:px-8 space-y-6">
          <div className="text-start space-y-1">
            <h2
              className={`text-2xl sm:text-3xl font-semibold text-[#262321] ${
                isAr ? "font-serif-ar" : "font-serif-en"
              }`}
            >
              {isAr ? "ماذا يحدث للقطعة من أول ما تكتبها" : "What happens to one item, from the day you enter it"}
            </h2>
            <p className="text-xs sm:text-sm text-[#77716E]">
              {isAr
                ? "أربع خطوات، ولا تكتب شيئًا مرتين."
                : "Four steps, and nothing typed twice."}
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {workflowSteps.map((step, idx) => {
              const isSelected = activeWorkflowStep === idx;
              return (
                <button
                  key={idx}
                  onClick={() => setActiveWorkflowStep(idx)}
                  className={`text-start p-5 rounded-2xl border transition-all ${
                    isSelected
                      ? "border-[#651E2C] bg-[#FFFFFF] shadow-lg ring-1 ring-[#651E2C]"
                      : "border-[#DECFC0] bg-[#FFFFFF]/70 hover:bg-[#FFFFFF]"
                  }`}
                >
                  <div className="text-xs font-bold text-[#651E2C] mb-2">
                    {isAr ? step.badgeAr : step.badgeEn}
                  </div>
                  <h3 className="font-bold text-sm text-[#262321] mb-1">
                    {isAr ? step.titleAr : step.titleEn}
                  </h3>
                  <p className="text-xs text-[#77716E] leading-relaxed">
                    {isAr ? step.descAr : step.descEn}
                  </p>
                </button>
              );
            })}
          </div>
        </div>

        {/* 4. Bottom Conversion Banner */}
        <div className="mx-auto max-w-5xl px-4 sm:px-6 lg:px-8">
          <div className="rounded-3xl bg-[#35151D] text-[#FAF6F0] p-8 sm:p-12 text-center space-y-5 shadow-2xl">
            <h2
              className={`text-2xl sm:text-3xl lg:text-4xl font-normal tracking-tight ${
                isAr ? "font-serif-ar" : "font-serif-en"
              }`}
            >
              {isAr
                ? "جرّبه على أصنافك أنت."
                : "Try it on your own products."}
            </h2>
            <p className="text-xs sm:text-sm text-[#E7D6C1]/80 max-w-md mx-auto">
              {isAr
                ? `${TRIAL_DAYS} يومًا بدون بطاقة بنكية.`
                : `${TRIAL_DAYS} days, no bank card.`}
            </p>
            <div className="pt-2">
              <MizanMagnetic>
                <Button
                  size="lg"
                  className="bg-[#651E2C] text-[#FAF6F0] hover:bg-[#521723] rounded-full px-8 py-3.5 text-sm font-semibold shadow-lg"
                  render={<Link to="/signup" />}
                  nativeButton={false}
                >
                  <span>{isAr ? "ابدأ التجربة المجانية" : "Start the free trial"}</span>
                  {isAr ? <ArrowLeft className="h-4 w-4 ms-2" /> : <ArrowRight className="h-4 w-4 ms-2" />}
                </Button>
              </MizanMagnetic>
            </div>
          </div>
        </div>
      </div>
    </MarketingLayout>
  );
}
