import { Link } from "@app/seo/LocaleLink";
import {
  Eye,
  Target,
  Shield,
  ArrowRight,
  ArrowLeft,
  Building2,
  MessageCircle,
} from "lucide-react";
import { BUSINESS, PHONE_HREF, whatsappHref } from "@app/features/legal/business";
import { Button } from "@/components/kit/button";
import { MarketingLayout } from "./MarketingLayout";
import { useTranslation } from "@/i18n";
import { assetUrl } from "@/lib/utils";
import { motion } from "motion/react";
import { MizanMagnetic } from "@/components/motion/MizanMagnetic";

export default function AboutPage() {
  const { locale } = useTranslation();
  const isAr = locale === "ar";

  const pillars = [
    {
      icon: Target,
      titleAr: "لمن",
      titleEn: "Who it's for",
      descAr: "محل عنده ورشة صيانة أو موقع أو يريدهما، ولا يريد أن يكتب الصنف أكثر من مرة.",
      descEn: "A shop that has a workshop or a website, or wants one, and doesn't want to type a product in twice.",
    },
    {
      icon: Eye,
      titleAr: "بوضوح",
      titleEn: "In the open",
      descAr: "الأسعار مكتوبة، ولا يتجدد شيء تلقائيًا، وما لا يفعله ميزان الآن مكتوب في الصفحة الرئيسية.",
      descEn: "Prices are published, nothing renews by itself, and what Mizan doesn't do yet is written on the home page.",
    },
    {
      icon: Shield,
      titleAr: "بياناتك",
      titleEn: "Your data",
      descAr: "تنزّل أصنافك ومبيعاتك وعملاءك إكسل في أي وقت، حتى بعد انتهاء الاشتراك.",
      descEn: "Download your products, sales and customers to Excel at any time, even after your subscription ends.",
    },
  ];

  const ArrowIcon = isAr ? ArrowLeft : ArrowRight;

  return (
    <MarketingLayout>
      <div className="py-12 sm:py-20 bg-[#FAF6F0] text-[#262321] transition-colors">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 space-y-20">
          
          {/* 1. Split Hero Section */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
            {/* Left Column: Modern Architectural Building Photo */}
            <div className="lg:col-span-6 flex justify-center lg:justify-start order-2 lg:order-1">
              <div className="relative w-full max-w-lg aspect-[4/3] rounded-3xl overflow-hidden border border-[#E7D6C1] shadow-xl bg-white p-2">
                <img
                  src={assetUrl("assets/marketing/about-building.webp")}
                  alt=""
                  width={308}
                  height={184}
                  decoding="async"
                  className="w-full h-full object-cover rounded-2xl hover:scale-105 transition-transform duration-700"
                />
              </div>
            </div>

            {/* Right Column: "من نحن" and Heading */}
            <div className="lg:col-span-6 space-y-6 text-start order-1 lg:order-2">
              <div className="inline-flex items-center gap-2 rounded-full border border-[#E7D6C1] bg-white px-3.5 py-1 text-xs font-semibold text-[#651E2C] shadow-xs">
                <Building2 className="size-3.5 text-[#B86B76]" />
                <span>{isAr ? "عن ميزان" : "About Mizan"}</span>
              </div>

              <h1 className="font-display text-4xl sm:text-5xl lg:text-6xl font-normal text-[#262321] leading-[1.35]">
                {isAr ? (
                  <>
                    نظام لمحلك، <br />
                    <span className="text-[#651E2C]">من السويس.</span>
                  </>
                ) : (
                  <>
                    A system for your shop, <br />
                    <span className="italic text-[#651E2C]">made in Suez.</span>
                  </>
                )}
              </h1>

              <p className="text-base sm:text-lg text-[#77716E] font-body leading-relaxed max-w-xl">
                {isAr
                  ? "ميزان كاشير ومخزون وتذاكر صيانة وموقع للمحل، كلها تقرأ من نفس الأصناف."
                  : "Mizan is a till, stock, repair tickets and a website for the shop, all reading from the same products."}
              </p>

              <div className="pt-2 flex flex-wrap gap-4">
                <MizanMagnetic>
                  <Button
                    nativeButton={false}
                    render={<Link to="/signup" />}
                    size="lg"
                    className="rounded-xl bg-[#651E2C] px-7 py-3.5 text-xs font-bold text-white shadow-md hover:bg-[#521723]"
                  >
                    <span>{isAr ? "ابدأ التجربة المجانية" : "Start the free trial"}</span>
                    <ArrowIcon className="size-4 ms-2" />
                  </Button>
                </MizanMagnetic>
                <MizanMagnetic>
                  <Button
                    nativeButton={false}
                    render={<Link to="/contact" />}
                    variant="outline"
                    size="lg"
                    className="rounded-xl border-[#E7D6C1] bg-white px-7 py-3.5 text-xs font-bold text-[#262321] hover:bg-[#FAF6F0] shadow-xs"
                  >
                    <span>{isAr ? "تواصل معنا" : "Contact Us"}</span>
                  </Button>
                </MizanMagnetic>
              </div>
            </div>
          </div>

          {/* 2. Three Circular Pillar Cards (رؤيتنا، مهمتنا، قيمنا) */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
            {pillars.map((pil, idx) => {
              const Icon = pil.icon;
              return (
                <motion.div
                  key={idx}
                  whileHover={{ y: -6 }}
                  transition={{ duration: 0.25, ease: "easeOut" }}
                  className="flex flex-col items-center text-center space-y-4 rounded-3xl border border-[#E7D6C1] bg-white/70 p-8 shadow-xs hover:bg-white hover:shadow-md transition-all"
                >
                  <div className="flex size-16 items-center justify-center rounded-full bg-[#F5EBDD] border border-[#E7D6C1] text-[#651E2C] shadow-xs">
                    <Icon className="size-7" />
                  </div>

                  <h3 className="font-display text-2xl font-normal text-[#262321]">
                    {isAr ? pil.titleAr : pil.titleEn}
                  </h3>

                  <p className="text-xs sm:text-sm text-[#77716E] leading-relaxed max-w-xs">
                    {isAr ? pil.descAr : pil.descEn}
                  </p>
                </motion.div>
              );
            })}
          </div>

          {/* 3. Who's behind Mizan */}
          <div className="mx-auto max-w-3xl space-y-4 border-t border-[#E7D6C1] pt-12 text-center">
            <h2 className="font-display text-3xl font-normal text-[#262321] sm:text-4xl">
              {isAr ? "من وراء ميزان" : "Who's behind Mizan"}
            </h2>
            <p className="text-sm leading-relaxed text-[#4D4744] sm:text-base">
              {isAr
                ? `ميزان مشروع مصري يطوّره ويديره ${BUSINESS.seller.ar} من ${BUSINESS.city.ar}. ونرد بأنفسنا على كل رسالة.`
                : `Mizan is an Egyptian product built and run by ${BUSINESS.seller.en} in ${BUSINESS.city.en}. We answer every message ourselves.`}
            </p>
            <div className="flex flex-wrap items-center justify-center gap-3 pt-2 text-sm">
              <a
                href={whatsappHref()}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-2 rounded-full bg-[#651E2C] px-5 py-2.5 font-semibold text-[#FAF6F0] hover:bg-[#521723]"
              >
                <MessageCircle className="size-4" /> {isAr ? "راسلنا على واتساب" : "Message us on WhatsApp"}
              </a>
              <a href={PHONE_HREF} dir="ltr" className="font-mono font-semibold text-[#651E2C] hover:underline">
                {BUSINESS.phoneDisplay}
              </a>
            </div>
          </div>

        </div>
      </div>
    </MarketingLayout>
  );
}
