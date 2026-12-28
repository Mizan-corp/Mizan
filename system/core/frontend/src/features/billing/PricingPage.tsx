import { useState, useEffect, type ComponentProps, type ComponentType, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Check,
  Sparkles,
  ChevronDown,
} from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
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
  isUnlimited,
  limitText,
  type ComparisonValue,
  type Plan,
  type PlanLimits,
} from "@/lib/plans";
import { APP_KIND, appUrl } from "@/lib/urls";
import { Button, buttonVariants } from "@/components/kit/button";
import { Badge } from "@/components/kit/badge";
import { toast as sonnerToast } from "sonner";
import { useTranslation } from "@/i18n";
import { motion } from "motion/react";
import { MizanMagnetic } from "@/components/motion/MizanMagnetic";
import { InvoiceLimitNotice, upgradeLabel, type InvoiceQuota } from "./InvoiceLimitNotice";
import { PRICING_FAQS } from "./pricingFaqs";

interface SubscriptionInfo {
  plan: string;
  limits: {
    max_users: number;
    max_branches: number;
    max_monthly_sales: number;
  };
  usage: {
    current_users: number;
    current_branches: number;
    current_monthly_sales: number;
  };
  is_trial: boolean;
  trial_remaining_days: number | null;
  is_writable: boolean;
  quotas?: { monthly_sales: InvoiceQuota };
}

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
 * visitors; the system app renders it inside the app shell for upgrades.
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
  const { user, tenant } = useAuth();
  const navigate = useNavigate();
  const { locale } = useTranslation();
  const isAr = locale === "ar";

  const [billingCycle, setBillingCycle] = useState<"monthly" | "annual">("monthly");
  // The price animates when the visitor changes the billing cycle, not on the first paint.
  const [priceChanged, setPriceChanged] = useState(false);

  // Live Subscription Status (if logged in)
  const [subInfo, setSubInfo] = useState<SubscriptionInfo | null>(null);

  const [openFaq, setOpenFaq] = useState<number | null>(null);

  // Load tenant subscription info if logged in
  useEffect(() => {
    if (user && tenant) {
      api
        .get<SubscriptionInfo>("/billing/subscription")
        .then((res) => setSubInfo(res))
        .catch(() => {
          /* ignore error if not tenant admin */
        });
    }
  }, [user, tenant]);

  function handlePlanClick(p: Plan) {
    if (p.price_egp == null) {
      // Sold by agreement: the website's contact page, whoever is signed in.
      if (APP_KIND === "website") navigate(sitePath("/contact"));
      else window.location.assign(appUrl("website", "/contact"));
      return;
    }
    if (!user && ownerPanel) {
      // A signed-in owner chooses the workspace, then pays in the owner panel.
      ownerPanel(p.id === "trial" ? "/" : `/?plan=${p.id}&cycle=${billingCycle}`);
      return;
    }
    if (!user) {
      if (APP_KIND === "website") navigate(sitePath("/signup"));
      else window.location.assign(appUrl("website", "/signup"));
      return;
    }
    if (p.id === "trial") {
      sonnerToast.info(
        isAr
          ? "أنت مفعّل بالفعل على المنصة أو يمكنك اختيار إحدى الباقات الإنتاجية"
          : "You are already active or can choose an active production plan"
      );
      return;
    }
    // Subscribing happens from the owner panel, never inside a workspace.
    const target = tenant?.id ? `/workspaces/${tenant.id}?plan=${p.id}&cycle=${billingCycle}` : "/";
    window.location.assign(appUrl("owner", target));
  }

  const isCurrentPlan = (planId: string) => tenant?.plan === planId;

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
                ? "باقات اشتراك مرنة بالجنيه المصري"
                : "Flexible pricing in Egyptian pounds"}
            </span>
          </div>

          <h1 className="font-display text-4xl sm:text-5xl lg:text-6xl font-normal tracking-tight text-foreground leading-[1.15]">
            {isAr ? (
              <>
                استثمار مدروس وشفاف <br />
                <span className="italic text-primary">لتحقيق التوازن التشغيلي</span>
              </>
            ) : (
              <>
                Predictable, transparent investment <br />
                <span className="italic text-primary">in your operational balance</span>
              </>
            )}
          </h1>

          <p className="mx-auto max-w-2xl text-base sm:text-lg text-muted-foreground font-body leading-relaxed">
            {isAr
              ? "اختر الباقة المناسبة لحجم منشأتك. تدفع شهرًا أو سنة مقدمًا، ولا يتجدد شيء تلقائيًا."
              : "Choose the plan that fits your size. You pay for a month or a year in advance, and nothing renews by itself."}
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
                <span>{isAr ? "الدفع الشهري" : "Monthly Billing"}</span>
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
                <span>{isAr ? "الدفع السنوي" : "Annual Billing"}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                    billingCycle === "annual"
                      ? "bg-primary-foreground/20 text-primary-foreground"
                      : "bg-primary/20 text-primary"
                  }`}
                >
                  {isAr ? `ادفع ${ANNUAL_MONTHS} أشهر فقط` : `Pay for ${ANNUAL_MONTHS} months`}
                </span>
              </button>
            </div>

            {/* Plans are sold in Egyptian pounds only: the price shown is the price charged. */}
          </div>

          {/* Active Tenant Workspace Quota Status */}
          {tenant && subInfo && (
            <div className="mx-auto mt-6 max-w-2xl rounded-2xl border border-primary/30 bg-card p-4 text-start shadow-xs">
              <div className="flex items-center justify-between border-b border-border pb-3">
                <div className="flex items-center gap-2">
                  <span className="size-2 rounded-full bg-emerald-600 animate-pulse" />
                  <span className="text-xs font-semibold text-foreground">
                    {isAr ? "المساحة النشطة:" : "Active Workspace:"}{" "}
                    <span className="font-bold text-primary">{tenant.name}</span>
                  </span>
                  <Badge variant="outline" className="text-[10px] text-primary border-primary/40">
                    {tenant.plan.toUpperCase()}
                  </Badge>
                </div>
                {subInfo.is_trial && (
                  <span className="text-xs font-medium text-amber-700 font-mono">
                    {isAr ? `${subInfo.trial_remaining_days} يوم متبقي بالتجربة` : `${subInfo.trial_remaining_days} days trial left`}
                  </span>
                )}
              </div>
              <div className="mt-3 grid grid-cols-3 gap-3 text-xs">
                <div className="rounded-xl border border-border bg-background p-2.5">
                  <span className="text-[11px] text-muted-foreground block">{isAr ? "المستخدمون:" : "Users:"}</span>
                  <span className="font-bold font-mono text-foreground">
                    {subInfo.usage.current_users} / {isUnlimited("max_users", subInfo.limits.max_users) ? "∞" : subInfo.limits.max_users}
                  </span>
                </div>
                <div className="rounded-xl border border-border bg-background p-2.5">
                  <span className="text-[11px] text-muted-foreground block">{isAr ? "الفروع:" : "Branches:"}</span>
                  <span className="font-bold font-mono text-foreground">
                    {subInfo.usage.current_branches} / {isUnlimited("max_branches", subInfo.limits.max_branches) ? "∞" : subInfo.limits.max_branches}
                  </span>
                </div>
                <div className="rounded-xl border border-border bg-background p-2.5">
                  <span className="text-[11px] text-muted-foreground block">{isAr ? "فواتير البيع هذا الشهر:" : "Sales invoices this month:"}</span>
                  <span className="font-bold font-mono text-foreground">
                    {subInfo.usage.current_monthly_sales} / {isUnlimited("max_monthly_sales", subInfo.limits.max_monthly_sales) ? "∞" : subInfo.limits.max_monthly_sales}
                  </span>
                </div>
              </div>
              {subInfo.quotas?.monthly_sales.notice && (
                <div className="mt-3">
                  <InvoiceLimitNotice quota={subInfo.quotas.monthly_sales} lang={isAr ? "ar" : "en"}
                    action={<a href={appUrl("owner", `/workspaces/${tenant.id}`)} className={buttonVariants({ size: "sm" })}>{upgradeLabel(isAr ? "ar" : "en")}</a>} />
                </div>
              )}
            </div>
          )}
        </div>

        {/* 2. Three Editorial Luxury Pricing Cards matching Screen 6 (06_pricing.png) */}
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 gap-8 lg:grid-cols-3 items-stretch">
            {commercialPlans.map((plan) => {
              const isPopular = plan.popular;
              const isCurrent = isCurrentPlan(plan.id);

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
                        {isAr ? "المزايا المتضمنة:" : "Included Capabilities:"}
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
                          : isCurrent
                          ? isAr
                            ? "باقتك الحالية"
                            : "Current Active Plan"
                          : user
                          ? isAr
                            ? "الترقية والاشتراك"
                            : "Upgrade & Subscribe"
                          : ownerPanel
                          ? isAr
                            ? "اختر الباقة من لوحتك"
                            : "Choose it in your panel"
                          : isAr
                          ? "ابدأ الفترة التجريبية"
                          : `Start ${TRIAL_DAYS}-Day Free Trial`}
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
              {isAr ? "جدول المقارنة التفصيلي للميزات" : "Comprehensive Feature Comparison"}
            </h2>
            <p className="text-xs text-muted-foreground">
              {isAr
                ? "الحدود وما تشمله كل باقة"
                : "The limits, and what each plan includes"}
            </p>
            <p className="text-xs text-muted-foreground">{INVOICE_LIMIT.rule[lang]}</p>
          </div>

          <div className="overflow-x-auto rounded-2xl border border-border bg-card shadow-xs">
            <table className="w-full text-start text-xs text-foreground">
              <thead>
                <tr className="border-b border-border bg-background text-muted-foreground">
                  <th className="py-4 px-6 text-start font-bold uppercase tracking-wider">
                    {isAr ? "الميزة / القدرة" : "Feature / Capability"}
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
              {isAr ? "الأسئلة الشائعة حول الباقات والسداد" : "Frequently Asked Questions"}
            </h2>
            <p className="text-xs text-muted-foreground">
              {isAr ? "إجابات شفافة عن الفوترة والتجديد وإلغاء الاشتراك" : "Transparent answers about billing, upgrades, and cancellations"}
            </p>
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
                  ? "تواصل معنا لنتفق على باقة المؤسسات، أو تشغيل ميزان على أجهزتك، أو نقل بياناتك الحالية."
                  : "Talk to us about the Enterprise plan, running Mizan on your own computers, or bringing your existing data over."}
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
                    {isAr ? "تجربة مجانية فورية" : `Start ${TRIAL_DAYS}-Day Free Trial`}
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
