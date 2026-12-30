import { useState, type ComponentProps, type ComponentType, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Check,
  Sparkles,
  ChevronDown,
} from "lucide-react";
import {
  ALL_ACTIVITIES,
  ANNUAL_MONTHS,
  COMPARISON,
  HOW_TO_PAY,
  INVOICE_LIMIT,
  LIMIT_LABELS,
  PLANS,
  SETUP,
  TRIAL_DAYS,
  TRIAL_SUMMARY,
  limitText,
  type ComparisonValue,
  type Plan,
  type PlanLimits,
} from "@/lib/plans";
import { APP_KIND, appUrl } from "@/lib/urls";
import { Button } from "@/components/kit/button";
import { useTranslation } from "@/i18n";
import { motion } from "motion/react";
import { MizanMagnetic } from "@/components/motion/MizanMagnetic";
import { PRICING_FAQS } from "./pricingFaqs";

function PlainLayout({ children }: { children: ReactNode }) {
  return <>{children}</>;
}

/** Links that live on the website: in-app on the website, absolute elsewhere. */
function SiteLink({ to, ...rest }: { to: string } & Omit<ComponentProps<"a">, "href">) {
  return APP_KIND === "website" ? <Link to={to} {...rest} /> : <a href={appUrl("website", to)} {...rest} />;
}

const samePath = (path: string) => path;

/**
 * Plans & checkout. The website renders it inside its marketing layout for
 * visitors. A workspace's own plan is a page of its settings.
 */
export default function PricingPage({
  layout: Layout = PlainLayout,
  ownerPanel = null,
  sitePath = samePath,
}: {
  layout?: ComponentType<{ children: ReactNode }>;
  /** On the website, for a signed-in owner (#79): opens a path of the owner panel with their session. */
  ownerPanel?: ((path: string) => void) | null;
  /** On the website: a page's address in the visitor's language ("/signup" → "/en/signup"). */
  sitePath?: (path: string) => string;
}) {
  const navigate = useNavigate();
  const { locale } = useTranslation();
  const isAr = locale === "ar";

  const [billingCycle, setBillingCycle] = useState<"monthly" | "annual">("monthly");
  // The price animates when the visitor changes the billing cycle, not on the first paint.
  const [priceChanged, setPriceChanged] = useState(false);

  const [openFaq, setOpenFaq] = useState<number | null>(null);

  function handlePlanClick(p: Plan) {
    if (p.price_egp == null) {
      // Sold by agreement: the website's contact page, whoever is signed in.
      if (APP_KIND === "website") navigate(sitePath("/contact"));
      else window.location.assign(appUrl("website", "/contact"));
      return;
    }
    if (ownerPanel) {
      // A signed-in owner chooses the workspace, then pays in the owner panel.
      ownerPanel(p.id === "trial" ? "/" : `/?plan=${p.id}&cycle=${billingCycle}`);
      return;
    }
    if (APP_KIND === "website") navigate(sitePath("/signup"));
    else window.location.assign(appUrl("website", "/signup"));
  }

  // Filter the 3 paid commercial plans for the main luxury cards
  const commercialPlans = PLANS.filter((p) => p.id !== "trial");

  // The comparison comes from the plans file: the limits billing enforces, then the file's rows.
  const lang = isAr ? "ar" : "en";
  const limitKeys: (keyof PlanLimits)[] = ["max_users", "max_branches", "max_monthly_sales", "max_storage_mb"];
  const comparisonFeatures: { name: string; values: Record<string, string | boolean> }[] = [
    ...limitKeys.map((k) => ({
      name: LIMIT_LABELS[k][lang],
      values: Object.fromEntries(commercialPlans.map((p) => [p.id, limitText(k, p.limits[k], lang)])),
    })),
    {
      name: isAr ? "الأنشطة المتاحة" : "Business activities",
      values: Object.fromEntries(commercialPlans.map((p) => [p.id, isAr ? "كلها" : "All"])),
    },
    ...COMPARISON.map((row) => ({
      name: row.label[lang],
      values: Object.fromEntries(
        commercialPlans.map((p) => {
          const v: ComparisonValue = row.values[p.id];
          return [p.id, typeof v === "boolean" ? v : v[lang]];
        }),
      ),
    })),
  ];


  return (
    <Layout>
      <div className="py-16 sm:py-24 space-y-20 bg-background text-foreground transition-colors">
        {/* 1. Hero Section */}
        <div className="mx-auto max-w-4xl px-4 sm:px-6 lg:px-8 text-center space-y-6">
          <div className="inline-flex items-center gap-2 rounded-full border border-border bg-card/80 px-4 py-1.5 text-xs font-semibold text-primary shadow-xs">
            <Sparkles className="size-3.5 text-primary" />
            <span>
              {isAr
                ? "الأسعار بالجنيه المصري"
                : "Prices in Egyptian pounds"}
            </span>
          </div>

          <h1 className="font-display text-4xl sm:text-5xl lg:text-6xl font-normal text-foreground leading-[1.35]">
            {isAr ? (
              <>
                سعر واضح لكل باقة، <br />
                <span className="text-primary">والموقع ضمنه.</span>
              </>
            ) : (
              <>
                One clear price per plan, <br />
                <span className="italic text-primary">with the website in it.</span>
              </>
            )}
          </h1>

          <p className="mx-auto max-w-2xl text-base sm:text-lg text-muted-foreground font-body leading-relaxed">
            {isAr
              ? "تدفع شهرًا أو سنة مقدمًا، ولا يتجدد شيء تلقائيًا."
              : "You pay for a month or a year in advance, and nothing renews by itself."}
          </p>
          <p className="mx-auto max-w-2xl text-sm text-muted-foreground font-body leading-relaxed">
            <span className="font-semibold text-foreground">{ALL_ACTIVITIES[lang]}.</span> {TRIAL_SUMMARY[lang]}
          </p>

          {/* Billing cycle toggle */}
          <div className="pt-4 flex flex-wrap items-center justify-center gap-4">
            {/* Monthly / Annual Toggle with sliding layoutId indicator */}
            <div className="relative inline-flex items-center rounded-full border border-border bg-card p-1 shadow-xs">
              <button
                type="button"
                onClick={() => { setBillingCycle("monthly"); setPriceChanged(true); }}
                className={`relative z-10 rounded-full px-5 py-2 text-xs font-semibold transition-colors ${
                  billingCycle === "monthly"
                    ? "text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {billingCycle === "monthly" && (
                  <motion.div
                    layoutId="billingToggleActive"
                    transition={{ type: "spring", stiffness: 450, damping: 30 }}
                    className="absolute inset-0 rounded-full bg-primary shadow-xs z-[-1]"
                  />
                )}
                <span>{isAr ? "شهري" : "Monthly"}</span>
              </button>
              <button
                type="button"
                onClick={() => { setBillingCycle("annual"); setPriceChanged(true); }}
                className={`relative z-10 rounded-full px-5 py-2 text-xs font-semibold transition-colors flex items-center gap-1.5 ${
                  billingCycle === "annual"
                    ? "text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {billingCycle === "annual" && (
                  <motion.div
                    layoutId="billingToggleActive"
                    transition={{ type: "spring", stiffness: 450, damping: 30 }}
                    className="absolute inset-0 rounded-full bg-primary shadow-xs z-[-1]"
                  />
                )}
                <span>{isAr ? "سنوي" : "Yearly"}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                    billingCycle === "annual"
                      ? "bg-primary-foreground/20 text-primary-foreground"
                      : "bg-primary/20 text-primary"
                  }`}
                >
                  {isAr ? `12 شهرًا بسعر ${ANNUAL_MONTHS}` : `12 months for the price of ${ANNUAL_MONTHS}`}
                </span>
              </button>
            </div>

            {/* Plans are sold in Egyptian pounds only: the price shown is the price charged. */}
          </div>
        </div>

        {/* 2. Three Editorial Luxury Pricing Cards matching Screen 6 (06_pricing.png) */}
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 gap-8 lg:grid-cols-3 items-stretch">
            {commercialPlans.map((plan) => {
              const isPopular = plan.popular;

              const annual = billingCycle === "annual";
              // The amount paid at once, in full: a year isn't shown as a rounded monthly figure.
              const price = annual ? plan.price_annual_egp : plan.price_egp;
              const period = annual ? (isAr ? "ج.م / سنة" : "EGP / year") : isAr ? "ج.م / شهر" : "EGP / month";

              return (
                <div
                  key={plan.id}
                  className={`relative flex flex-col justify-between rounded-3xl transition-all duration-300 p-8 sm:p-10 ${
                    isPopular
                      ? "border-2 border-primary bg-gradient-to-b from-primary/10 via-card to-card shadow-xl shadow-primary/10 ring-1 ring-primary"
                      : "border border-border bg-card/90 hover:bg-card shadow-xs"
                  }`}
                >
                  {isPopular && (
                    <div className="absolute -top-3.5 start-1/2 -translate-x-1/2 rounded-full bg-primary px-4 py-1 text-[11px] font-bold text-primary-foreground shadow-xs">
                      {isAr ? "نرشّحها" : "Recommended"}
                    </div>
                  )}

                  <div className="space-y-6">
                    <div>
                      <h2 className="font-display text-2xl font-bold text-foreground">
                        {isAr ? plan.name.split("(")[0].trim() : plan.en.name}
                      </h2>
                      <p className="mt-2 text-xs text-muted-foreground leading-relaxed">
                        {isAr ? plan.tagline : plan.en.tagline}
                      </p>
                    </div>

                    <div className="border-y border-border py-5">
                      <div className="flex items-baseline gap-1.5 overflow-hidden">
                        <span className="font-display text-4xl sm:text-5xl font-normal text-foreground font-mono">
                          <motion.span
                            key={price ?? "contact"}
                            initial={priceChanged ? { opacity: 0, y: -8 } : false}
                            animate={{ opacity: 1, y: 0 }}
                            transition={{ duration: 0.25 }}
                            className="inline-block"
                          >
                            {price == null ? (isAr ? "كلّمنا" : "Contact us") : price.toLocaleString("en-US")}
                          </motion.span>
                        </span>
                        {price != null && (
                          <span className="text-xs font-semibold text-muted-foreground">
                            {period}
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-[11px] text-primary font-medium">
                        {price == null
                          ? (isAr ? "السعر بالاتفاق حسب احتياجك" : "Priced by agreement, for what you need")
                          : annual
                          ? (isAr ? `سنة كاملة بسعر ${ANNUAL_MONTHS} أشهر` : `A full year for the price of ${ANNUAL_MONTHS} months`)
                          : (isAr ? "تدفع كل شهر مقدمًا" : "Paid month by month, in advance")}
                      </p>
                    </div>

                    <div className="space-y-3">
                      <p className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        {isAr ? "في الباقة:" : "In the plan:"}
                      </p>
                      <ul className="space-y-2.5 text-xs text-foreground">
                        {(isAr ? plan.features : plan.en.features).map((feat, idx) => (
                          <li key={idx} className="flex items-start gap-2.5 leading-relaxed">
                            <span className="mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full bg-background text-primary border border-border">
                              <Check className="size-2.5 stroke-[3]" />
                            </span>
                            <span>{feat}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  <div className="mt-8 pt-6 border-t border-border">
                    <MizanMagnetic className="w-full">
                      <Button
                        onClick={() => handlePlanClick(plan)}
                        size="lg"
                        className={`w-full rounded-xl py-3 text-xs font-bold transition-all ${
                          isPopular
                            ? "bg-primary text-primary-foreground hover:bg-primary-hover shadow-md"
                            : "border border-border bg-background text-foreground hover:bg-muted"
                        }`}
                      >
                        {price == null
                          ? isAr
                            ? "تواصل معنا"
                            : "Contact us"
                          : ownerPanel
                          ? isAr
                            ? "اختر الباقة من لوحتك"
                            : "Choose it in your panel"
                          : isAr
                          ? `جرّب ${TRIAL_DAYS} يومًا مجانًا`
                          : `Try it free for ${TRIAL_DAYS} days`}
                      </Button>
                    </MizanMagnetic>
                  </div>
                </div>
              );
            })}
          </div>
          <div className="mx-auto mt-10 max-w-3xl space-y-2 text-center text-sm leading-relaxed text-muted-foreground">
            <p>
              <span className="font-semibold text-foreground">{SETUP.price[lang]}</span>
              {SETUP.offer && ` ${SETUP.offer[lang]}`}
            </p>
            <p>{HOW_TO_PAY[lang]}</p>
          </div>
        </div>

        {/* 3. Detailed Feature Comparison Matrix */}
        <div className="mx-auto max-w-5xl px-4 sm:px-6 lg:px-8">
          <div className="text-center space-y-2 mb-8">
            <h2 className="font-display text-2xl sm:text-3xl font-normal text-foreground">
              {isAr ? "الفرق بين الباقات" : "What differs between the plans"}
            </h2>
            <p className="text-xs text-muted-foreground">
              {isAr
                ? "ما يختلف من باقة لأخرى، وما تجده فيها كلها."
                : "What changes from one plan to the next, and what they all have."}
            </p>
            <p className="text-xs text-muted-foreground">{INVOICE_LIMIT.rule[lang]}</p>
          </div>

          <div className="overflow-x-auto rounded-2xl border border-border bg-card shadow-xs">
            <table className="w-full text-start text-xs text-foreground">
              <thead>
                <tr className="border-b border-border bg-background text-muted-foreground">
                  <th className="py-4 px-6 text-start font-bold uppercase tracking-wider">
                    {isAr ? "البند" : "Item"}
                  </th>
                  {commercialPlans.map((p) => (
                    <th key={p.id} className={`py-4 px-4 text-center font-bold ${p.popular ? "text-primary bg-primary/5" : ""}`}>
                      {isAr ? p.name.replace(/^باقة\s+/, "") : p.en.name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {comparisonFeatures.map((row, idx) => (
                  <tr key={idx} className="hover:bg-background/50 transition-colors">
                    <td className="py-3.5 px-6 font-medium text-foreground">{row.name}</td>
                    {commercialPlans.map((p) => {
                      const v = row.values[p.id];
                      return (
                        <td key={p.id} className={`py-3.5 px-4 text-center ${p.popular ? "bg-primary/5" : ""}`}>
                          {typeof v === "boolean" ? (
                            v ? (
                              <Check className={`mx-auto size-4 stroke-[2.5] ${p.popular ? "text-primary" : "text-success"}`} />
                            ) : (
                              <span className="text-muted-foreground">—</span>
                            )
                          ) : (
                            <span className={`${/^[\d,]+$/.test(v) ? "font-mono" : ""} ${p.popular ? "font-bold text-primary" : "font-semibold"}`}>{v}</span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* 4. Frequently Asked Questions (FAQ Accordions) */}
        <div className="mx-auto max-w-3xl px-4 sm:px-6 lg:px-8 space-y-6">
          <div className="text-center space-y-2 mb-8">
            <h2 className="font-display text-2xl sm:text-3xl font-normal text-foreground">
              {isAr ? "أسئلة عن الباقات والدفع" : "Questions about plans and payment"}
            </h2>
          </div>

          <div className="space-y-3">
            {PRICING_FAQS.map((faq, idx) => {
              const isOpen = openFaq === idx;
              return (
                <div
                  key={idx}
                  className="rounded-xl border border-border bg-card overflow-hidden transition-all shadow-xs"
                >
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    aria-controls={`pricing-faq-${idx}`}
                    onClick={() => setOpenFaq(isOpen ? null : idx)}
                    className="w-full flex items-center justify-between p-5 text-start font-semibold text-xs sm:text-sm text-foreground hover:text-primary transition-colors"
                  >
                    <span>{isAr ? faq.qAr : faq.qEn}</span>
                    <ChevronDown
                      className={`size-4 text-muted-foreground transition-transform duration-200 shrink-0 ms-2 ${
                        isOpen ? "rotate-180 text-primary" : ""
                      }`}
                    />
                  </button>
                  {/* In the page even when closed: the answers are the FAQ structured data's text. */}
                  <div
                    id={`pricing-faq-${idx}`}
                    hidden={!isOpen}
                    className="px-5 pb-5 text-xs text-muted-foreground leading-relaxed border-t border-border/50 pt-3"
                  >
                    {isAr ? faq.aAr : faq.aEn}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* 5. Final CTA Banner */}
        <div className="mx-auto max-w-5xl px-4 sm:px-6 lg:px-8">
          <div className="rounded-3xl bg-brand-deep p-8 sm:p-12 text-center text-brand-deep-foreground space-y-6 shadow-xl relative overflow-hidden">
            <div className="relative z-10 space-y-3">
              <h2 className="font-display text-2xl sm:text-4xl font-normal tracking-tight text-brand-deep-foreground">
                {isAr ? "عندك فروع أكثر أو احتياج مختلف؟" : "More branches, or something different?"}
              </h2>
              <p className="mx-auto max-w-xl text-xs sm:text-sm text-brand-deep-foreground font-body leading-relaxed">
                {isAr
                  ? "كلّمنا لنتفق على باقة المؤسسات، أو نقل بياناتك الحالية."
                  : "Talk to us about the Enterprise plan, or bringing your existing data over."}
              </p>
              <div className="pt-2 flex flex-wrap items-center justify-center gap-3">
                <Button
                  render={<SiteLink to={sitePath("/contact")} />}
                  nativeButton={false}
                  size="lg"
                  className="bg-primary text-primary-foreground hover:bg-primary-hover rounded-full px-6 py-2.5 text-xs font-bold"
                >
                  {isAr ? "تواصل معنا" : "Contact us"}
                </Button>
                {ownerPanel ? (
                  <Button
                    onClick={() => ownerPanel("/")}
                    size="lg"
                    variant="outline"
                    className="border-border/30 bg-transparent text-brand-deep-foreground hover:bg-brand-deep-foreground/10 rounded-full px-6 py-2.5 text-xs font-bold"
                  >
                    {isAr ? "العودة إلى لوحتك" : "Back to your panel"}
                  </Button>
                ) : (
                  <Button
                    render={<SiteLink to={sitePath("/signup")} />}
                    nativeButton={false}
                    size="lg"
                    variant="outline"
                    className="border-border/30 bg-transparent text-brand-deep-foreground hover:bg-brand-deep-foreground/10 rounded-full px-6 py-2.5 text-xs font-bold"
                  >
                    {isAr ? `جرّب ${TRIAL_DAYS} يومًا مجانًا` : `Try it free for ${TRIAL_DAYS} days`}
                  </Button>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>

    </Layout>
  );
}
