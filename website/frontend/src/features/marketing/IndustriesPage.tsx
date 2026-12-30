import { useState } from "react";
import { Link } from "@app/seo/LocaleLink";
import {
  ShoppingCart,
  Laptop,
  Pill,
  HardHat,
  MessageCircle,
  Check,
  ArrowRight,
  ArrowLeft,
  Store,
} from "lucide-react";
import { Button } from "@/components/kit/button";
import { MarketingLayout } from "./MarketingLayout";
import { useTranslation } from "@/i18n";
import { PLANS, TRIAL_DAYS } from "@/lib/plans";

export default function IndustriesPage() {
  const { locale } = useTranslation();
  const isAr = locale === "ar";
  const [activeTab, setActiveTab] = useState("computers");

  const industries = [
    {
      id: "computers",
      icon: Laptop,
      sector: "retail",
      nameAr: "كمبيوتر وإلكترونيات",
      nameEn: "Computers and electronics",
      titleAr: "محلات الكمبيوتر والإلكترونيات والصيانة",
      titleEn: "Computer, electronics and repair shops",
      taglineAr: "تبيع الجهاز، وتستلم جهازًا للتصليح، ويطلب زبون من الموقع في نفس اليوم.",
      taglineEn: "Sell a laptop, take one in for repair and get a website order, all in one day.",
      descAr: "تسجّل بنشاط التجزئة، وأصنافك بمواصفاتها وصورها على الكاشير والموقع. وتذاكر الصيانة قسم تضيفه بعدها من صفحة «شكل الشغل»: كود لكل جهاز، وإيصال استلام، ورسالة واتساب مكتوبة ترسلها من رقم محلك.",
      descEn: "You sign up as a retail shop, with your products, their specs and their photos at the till and on the site. Repair tickets are a section you then add from the “How you work” page: a code for each device, an intake receipt, and a written WhatsApp message you send from your shop's number.",
      featuresAr: [
        "المعالج والرامات والتخزين في جدول مواصفات على صفحة الصنف",
        "العميل يتابع جهازه من موقعك بالكود ورقمه",
        "العميل يوافق على سعر التصليح نفسه، ولو تغيّر يوافق من جديد",
        "قطعة الغيار تخرج من مخزونك، وفاتورة التصليح تُعمل من التذكرة نفسها",
        "خانات تزيدها بنفسك على الصنف، مثل السيريال",
      ],
      featuresEn: [
        "Processor, memory and storage in a spec table on the product's page",
        "Customers follow their device on your site with the code and their number",
        "The customer approves the exact repair price, and again if it changes",
        "A part comes out of your stock, and the repair's invoice is made from the ticket itself",
        "Fields of your own on a product, such as a serial number",
      ],
      limitAr: "العربون لا يُسجَّل على التذكرة بعد.",
      limitEn: "A deposit can't be recorded on the ticket yet.",
    },
    {
      id: "retail",
      icon: ShoppingCart,
      sector: "retail",
      nameAr: "محلات التجزئة",
      nameEn: "Retail",
      titleAr: "أي محل تجزئة",
      titleEn: "Any retail shop",
      taglineAr: "أدوات منزلية، هدايا، لعب، إكسسوارات: نفس الكاشير ونفس الموقع.",
      taglineEn: "Housewares, gifts, toys, accessories: the same till and the same website.",
      descAr: "تبيع بالباركود، وتعرف رصيدك في كل فرع، وتعرض أصنافك على موقعك. ولو عندك ميزان يطبع ملصق باركود بالوزن، يقرؤه الكاشير.",
      descEn: "Sell by barcode, know your stock in each branch and show your products on your own site. If your scale prints weight barcodes, the till reads them.",
      featuresAr: [
        "سعر تجزئة وسعر جملة لكل صنف",
        "ملصقات باركود تطبعها لأصنافك",
        "الدفع كاش أو من المحفظة أو جزء من كل واحدة",
        "تعليق الفاتورة والرجوع إليها",
        "إغلاق الوردية بعدّ الدرج",
      ],
      featuresEn: [
        "A retail and a wholesale price for each product",
        "Barcode labels to print for your products",
        "Cash, a mobile wallet, or part of each",
        "Hold a sale and come back to it",
        "Close the shift by counting the drawer",
      ],
      limitAr: "كل مقاس أو لون يُسجَّل كصنف مستقل، فمحلات الملابس تحتاج إلى وقت أطول في الإدخال.",
      limitEn: "Each size or colour is a product of its own, so clothing shops will spend longer entering stock.",
    },
    {
      id: "building",
      icon: HardHat,
      sector: "electrical",
      nameAr: "كهرباء وسباكة ودهانات",
      nameEn: "Electrical and plumbing",
      titleAr: "الأدوات الكهربائية والصحية والدهانات والسيراميك",
      titleEn: "Electrical, plumbing, paint and tile shops",
      taglineAr: "بيع آجل بحد لكل عميل، وحساب لكل مورد.",
      taglineEn: "Credit sales with a limit per customer, and an account for each supplier.",
      descAr: "الكاشير والمخزون والمشتريات نفسها التي في محلات التجزئة، مع البيع على الحساب للمقاول والزبون الدائم، وتسجيل الكسر والتالف.",
      descEn: "The same till, stock and purchases as any retail shop, with selling on account to contractors and regulars, and a record of breakage.",
      featuresAr: [
        "البيع الآجل يتوقف لو تجاوز العميل حده",
        "بكم اشتريت الصنف من قبل، ومن أي مورد",
        "تبيع بالمتر أو بالكيلو بالكسور، مثل 2.5 متر",
        "أمر شراء تستلمه على دفعات",
        "تسجيل التالف والكسر بسببه",
      ],
      featuresEn: [
        "Credit sales stop when a customer passes the limit",
        "What you paid for a product before, and to whom",
        "Sell metres and kilos in fractions, such as 2.5 m",
        "Purchase orders you receive in parts",
        "Breakage and damage recorded with the reason",
      ],
      limitAr: "لكل صنف وحدة واحدة: ميزان لا يحوّل المتر إلى كرتونة.",
      limitEn: "Each product has one unit: Mizan doesn't turn metres into boxes.",
    },
    {
      id: "pharmacy",
      icon: Pill,
      sector: "pharmacy",
      nameAr: "الصيدليات",
      nameEn: "Pharmacies",
      titleAr: "الصيدليات",
      titleEn: "Pharmacies",
      taglineAr: "يبيع الأقرب انتهاءً، ويمنع بيع المنتهي.",
      taglineEn: "Sells the nearest expiry first and refuses expired stock.",
      descAr: "كل تشغيلة بتاريخ انتهائها، وقائمة بما قرب ينتهي. كلّمنا قبل أن تبدأ لنراجع معك ما تحتاجه صيدليتك.",
      descEn: "Each batch has its expiry date, and there's a list of what's about to expire. Talk to us before you start, so we can go through what your pharmacy needs.",
      featuresAr: [
        "قائمة بالأدوية التي قرب انتهاؤها",
        "تتبع التشغيلة: أين ذهبت",
        "أدوية الروشتة لا تُباع بدون بياناتها",
        "بدائل بنفس المادة الفعالة من أدويتك المسجلة",
      ],
      featuresEn: [
        "A list of medicines close to expiry",
        "Trace a batch to where it went",
        "Prescription medicines aren't sold without the prescription's details",
        "Alternatives with the same active ingredient, from the medicines you've entered",
      ],
      limitAr: "لا يوجد بيع بالشريط، ولا قائمة أدوية جاهزة، ولا ربط بشركات التأمين.",
      limitEn: "There's no selling by the strip, no ready-made drug list and no link to insurers.",
    },
    {
      id: "other",
      icon: MessageCircle,
      sector: null,
      nameAr: "نشاط آخر",
      nameEn: "Something else",
      titleAr: "نشاطك غير موجود هنا؟",
      titleEn: "Don't see your trade?",
      taglineAr: "لو تبيع بضاعة من محل، فغالبًا يناسبك قسم التجزئة.",
      taglineEn: "If you sell goods from a shop, retail will probably fit.",
      descAr: "اشرح لنا كيف تعمل، ونقول لك ما يغطيه ميزان اليوم وما لا يغطيه.",
      descEn: "Tell us how you work, and we'll say what Mizan covers today and what it doesn't.",
      featuresAr: ["مطعم أو مصنع أو مكتب خدمات: ميزان لا يناسبك الآن"],
      featuresEn: ["Restaurants, factories and service offices: Mizan isn't for you today"],
      limitAr: "",
      limitEn: "",
    },
  ];

  const firstPrice = PLANS.find((p) => p.price_egp)?.price_egp?.toLocaleString("en-US");
  const trialFacts = isAr
    ? [
        { value: `${TRIAL_DAYS} يومًا`, label: "تجربة بدون بطاقة بنكية" },
        { value: `${firstPrice} ج.م`, label: "في الشهر لأول باقة، والموقع ضمنها" },
      ]
    : [
        { value: `${TRIAL_DAYS} days`, label: "to try it, no bank card" },
        { value: `${firstPrice} EGP`, label: "a month for the first plan, website included" },
      ];

  const currentInd = industries.find((i) => i.id === activeTab) || industries[0];

  return (
    <MarketingLayout>
      <div className="py-12 sm:py-20 space-y-16 sm:space-y-24 bg-[#FAF6F0] text-[#262321]">
        {/* 1. Hero Header */}
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 text-center space-y-5">
          <div className="inline-flex items-center gap-2 rounded-full border border-[#DECFC0] bg-[#FAF0E4] px-4 py-1.5 text-xs font-semibold text-[#651E2C]">
            <Store className="h-3.5 w-3.5" />
            <span>{isAr ? "حسب نشاطك" : "By trade"}</span>
          </div>

          <h1
            className={`text-4xl sm:text-5xl lg:text-6xl font-normal text-[#262321] tracking-tight max-w-4xl mx-auto leading-tight ${
              isAr ? "font-serif-ar" : "font-serif-en"
            }`}
          >
            {isAr
              ? "ماذا يفعل ميزان لمحل مثل محلك؟"
              : "What does Mizan do for a shop like yours?"}
          </h1>

          <p className="max-w-2xl mx-auto text-sm sm:text-base text-[#77716E] leading-relaxed">
            {isAr
              ? "اختر نشاطك، واقرأ ما يعطيك إياه ميزان وما لا يعطيك."
              : "Pick your trade and read what Mizan gives you, and what it doesn't."}
          </p>

        </div>

        {/* 2. Trades */}
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3 sm:gap-4">
            {industries.map((ind) => {
              const Icon = ind.icon;
              const isSelected = activeTab === ind.id;
              return (
                <button
                  key={ind.id}
                  onClick={() => setActiveTab(ind.id)}
                  className={`p-4 sm:p-5 rounded-3xl border text-center transition-all flex flex-col items-center justify-center gap-3 ${
                    isSelected
                      ? "bg-[#FFFFFF] border-[#651E2C] shadow-lg ring-1 ring-[#651E2C] -translate-y-1"
                      : "bg-[#FFFFFF]/70 border-[#DECFC0] hover:bg-[#FFFFFF] hover:border-[#B86B76]"
                  }`}
                >
                  <div
                    className={`flex h-12 w-12 items-center justify-center rounded-2xl transition-colors ${
                      isSelected
                        ? "bg-[#651E2C] text-[#FAF6F0]"
                        : "bg-[#FAF0E4] text-[#651E2C]"
                    }`}
                  >
                    <Icon className="h-6 w-6" />
                  </div>
                  <span className="text-xs font-bold text-[#262321] leading-tight">
                    {isAr ? ind.nameAr : ind.nameEn}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {/* 3. Selected Industry Deep Dive Section */}
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="rounded-3xl border border-[#DECFC0] bg-[#FFFFFF] p-8 sm:p-12 shadow-xl space-y-8">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
              <div className="lg:col-span-7 space-y-4 text-start">
                <div className="flex items-center gap-3">
                  <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-[#FAF0E4] text-[#651E2C]">
                    {(() => {
                      const IndIcon = currentInd.icon;
                      return <IndIcon className="h-6 w-6 text-[#651E2C]" />;
                    })()}
                  </div>
                  <div>
                    <h2
                      className={`text-2xl sm:text-3xl font-bold text-[#262321] ${
                        isAr ? "font-serif-ar" : "font-serif-en text-3xl font-normal"
                      }`}
                    >
                      {isAr ? currentInd.titleAr : currentInd.titleEn}
                    </h2>
                    <p className="text-xs font-semibold text-[#651E2C] mt-0.5">
                      {isAr ? currentInd.taglineAr : currentInd.taglineEn}
                    </p>
                  </div>
                </div>

                <p className="text-xs sm:text-sm text-[#55504D] leading-relaxed pt-2">
                  {isAr ? currentInd.descAr : currentInd.descEn}
                </p>

                {/* Features Checkmarks */}
                <div className="pt-4 border-t border-[#E6DCD2] space-y-2.5">
                  <div className="text-xs font-bold uppercase tracking-wider text-[#77716E]">
                    {isAr ? "في التفاصيل" : "In detail"}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-[#262321]">
                    {(isAr ? currentInd.featuresAr : currentInd.featuresEn).map((f, idx) => (
                      <div key={idx} className="flex items-start gap-2">
                        <Check className="h-4 w-4 text-[#27835C] shrink-0 mt-0.5" />
                        <span>{f}</span>
                      </div>
                    ))}
                  </div>
                  {currentInd.limitAr && (
                    <p className="pt-2 text-xs sm:text-sm text-[#55504D] leading-relaxed">
                      <span className="font-semibold text-[#262321]">{isAr ? "اعرف قبل أن تبدأ: " : "Know before you start: "}</span>
                      {isAr ? currentInd.limitAr : currentInd.limitEn}
                    </p>
                  )}
                </div>
              </div>

              {/* Metrics & CTA Box (5 Cols) */}
              <div className="lg:col-span-5 rounded-2xl border border-[#DECFC0] bg-[#FAF0E4]/70 p-6 space-y-6">
                <div className="text-xs font-bold uppercase tracking-wider text-[#77716E] border-b border-[#DECFC0] pb-2">
                  {isAr ? "جرّبه على محلك" : "Try it on your shop"}
                </div>

                <div className="grid grid-cols-2 gap-3 text-center">
                  {trialFacts.map((m) => (
                    <div key={m.label} className="space-y-1">
                      <div className="text-base sm:text-lg font-bold text-[#651E2C]">{m.value}</div>
                      <div className="text-[11px] text-[#77716E] leading-tight">{m.label}</div>
                    </div>
                  ))}
                </div>

                <div className="pt-2">
                  <Button
                    size="lg"
                    className="w-full bg-[#651E2C] hover:bg-[#521723] text-[#FAF6F0] rounded-full text-xs font-semibold py-3 shadow-md"
                    render={<Link to={currentInd.sector ? `/signup?sector=${currentInd.sector}` : "/contact"} />}
                    nativeButton={false}
                  >
                    <span>
                      {currentInd.sector
                        ? isAr ? "ابدأ التجربة المجانية" : "Start the free trial"
                        : isAr ? "تواصل معنا" : "Contact us"}
                    </span>
                    {isAr ? <ArrowLeft className="h-3.5 w-3.5 ms-2" /> : <ArrowRight className="h-3.5 w-3.5 ms-2" />}
                  </Button>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* 4. Bottom Support Strip */}
        <div className="mx-auto max-w-4xl px-4 sm:px-6 lg:px-8 text-center space-y-4">
          <h2
            className={`text-2xl sm:text-3xl font-normal text-[#262321] ${
              isAr ? "font-serif-ar" : "font-serif-en"
            }`}
          >
            {isAr ? "اقرأ ما لا يفعله ميزان الآن" : "Read what Mizan doesn't do yet"}
          </h2>
          <p className="text-xs sm:text-sm text-[#77716E]">
            {isAr
              ? "القائمة قصيرة، وأهم ما فيها: ميزان غير مرتبط بالإيصال الإلكتروني لمصلحة الضرائب."
              : "The list is short, and the line that matters most is this: Mizan isn't connected to the tax authority's e-receipt system."}
          </p>
          <div className="pt-2">
            <a
              href={isAr ? "/#not-yet" : "/en#not-yet"}
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#651E2C] hover:underline"
            >
              <span>{isAr ? "شاهد القائمة" : "See the list"}</span>
              {isAr ? <ArrowLeft className="h-3.5 w-3.5" /> : <ArrowRight className="h-3.5 w-3.5" />}
            </a>
          </div>
        </div>
      </div>
    </MarketingLayout>
  );
}
