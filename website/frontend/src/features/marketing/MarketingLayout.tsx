import { useState, useEffect } from "react";
import { Link as RouterLink, useLocation } from "react-router-dom";
import { Link } from "@app/seo/LocaleLink";
import { motion, AnimatePresence, useReducedMotion } from "motion/react";
import {
  Menu,
  X,
  Globe,
  Search,
  ArrowRight,
  ArrowLeft,
  Lock,
  ChevronDown,
} from "lucide-react";
import { BUSINESS } from "@app/features/legal/business";
import { useTranslation } from "@/i18n";
import { alternatePath, basePath, withLang } from "@app/seo/paths";
import { useEntrance } from "@app/lib/entrance";
import { ANALYTICS_CONFIGURABLE, reopenConsent } from "@app/analytics/consent";
import { MizanLogo } from "@/components/MizanLogo";
import { SmoothScroll } from "@/components/SmoothScroll";
import { MizanReadingProgress } from "@/components/motion/MizanReadingProgress";
import { MizanCursor } from "@/components/motion/MizanCursor";
import { MizanMagnetic } from "@/components/motion/MizanMagnetic";
import { pageTransitionVariant } from "@/lib/motion";
import { appUrl } from "@/lib/urls";
import { TRIAL_DAYS } from "@/lib/plans";
import { toOwnerPanel, useOwner } from "@app/lib/ownerSession";
import { signOutEverywhere } from "@app/features/session/SessionRoutes";

interface NavSubItem {
  href: string;
  label: string;
}

interface NavEntry {
  href: string;
  label: string;
  hasDropdown: boolean;
  items?: NavSubItem[];
}

interface MarketingLayoutProps {
  children?: React.ReactNode;
  /** The "page not found" page: its language switch leads to the other language's home. */
  notFound?: boolean;
}

export function MarketingLayout({ children, notFound = false }: MarketingLayoutProps) {
  const location = useLocation();
  const owner = useOwner();
  const { locale, dir } = useTranslation();
  const shouldReduceMotion = useReducedMotion();
  const pageFrom = useEntrance("initial" as const);
  const current = basePath(location.pathname);
  // The other language's page (or its home). The choice is also remembered for the owner panel.
  const otherLang = locale === "ar" ? "en" : "ar";
  const switchTo = notFound ? withLang("/", otherLang) : alternatePath(location.pathname, otherLang);
  const rememberLang = () => {
    try {
      localStorage.setItem("mizan.locale", otherLang);
    } catch {
      /* not remembered */
    }
  };

  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [dropdownOpen, setDropdownOpen] = useState<string | null>(null);

  // Close mobile menu on route change
  useEffect(() => {
    setMobileMenuOpen(false);
    setDropdownOpen(null);
  }, [location.pathname]);

  const isAr = locale === "ar";
  const toPanel = () => toOwnerPanel();

  // Navigation Links matching Image 1 (EN) and Image 2 (AR)
  const navLinksEn: NavEntry[] = [
    {
      href: "/product",
      label: "Product",
      hasDropdown: true,
      items: [
        { href: "/product", label: "How Mizan works" },
        { href: "/features", label: "All features" },
        { href: "/demo", label: "Screens" },
        { href: "/docs", label: "User guide" },
      ],
    },
    {
      href: "/industries",
      label: "Your trade",
      hasDropdown: true,
      items: [
        { href: "/industries", label: "Computer, electronics and repair shops" },
        { href: "/industries", label: "Any retail shop" },
        { href: "/industries", label: "Electrical, plumbing, paint and tiles" },
        { href: "/industries", label: "Pharmacies" },
      ],
    },
    { href: "/demo", label: "Screens", hasDropdown: false },
    { href: "/pricing", label: "Pricing", hasDropdown: false },
    {
      href: "/blog",
      label: "Resources",
      hasDropdown: true,
      items: [
        { href: "/blog", label: "Blog" },
        { href: "/docs", label: "User guide" },
        { href: "/contact", label: "Help and support" },
      ],
    },
    { href: "/about", label: "About", hasDropdown: false },
  ];

  const navLinksAr: NavEntry[] = [
    {
      href: "/product",
      label: "المنتج",
      hasDropdown: true,
      items: [
        { href: "/product", label: "كيف يعمل ميزان" },
        { href: "/features", label: "كل المميزات" },
        { href: "/demo", label: "شاشات ميزان" },
        { href: "/docs", label: "دليل الاستخدام" },
      ],
    },
    {
      href: "/demo",
      label: "شاشات ميزان",
      hasDropdown: false,
    },
    {
      href: "/industries",
      label: "نشاطك",
      hasDropdown: true,
      items: [
        { href: "/industries", label: "الكمبيوتر والإلكترونيات والصيانة" },
        { href: "/industries", label: "أي محل تجزئة" },
        { href: "/industries", label: "الكهرباء والسباكة والدهانات والسيراميك" },
        { href: "/industries", label: "الصيدليات" },
      ],
    },
    { href: "/pricing", label: "الأسعار", hasDropdown: false },
    { href: "/about", label: "من نحن", hasDropdown: false },
    { href: "/blog", label: "المدونة", hasDropdown: false },
  ];

  const currentNav = isAr ? navLinksAr : navLinksEn;

  return (
    <SmoothScroll>
      <MizanReadingProgress color="#B86B76" height={2.5} />
      <MizanCursor />
      <div
        dir={dir}
        className={`min-h-screen flex flex-col bg-[#FAF6F0] text-[#262321] transition-colors duration-150 selection:bg-[#651E2C] selection:text-[#FAF6F0] ${
          isAr ? "font-body" : "font-sans"
        }`}
      >
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:start-3 focus:z-[70] focus:rounded-full focus:bg-[#651E2C] focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-[#FAF6F0]"
      >
        {isAr ? "تخطَّ إلى المحتوى" : "Skip to content"}
      </a>
      {/* 1. Top Navigation Bar — Warm Ivory Light background matching design */}
      <header className="sticky top-0 z-50 w-full border-b border-[#E6DCD2] bg-[#FAF6F0]/95 backdrop-blur-md">
        <div className="mx-auto flex h-20 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
          {/* Brand Logo */}
          <div className="flex items-center gap-3">
            <Link to="/" className="flex items-center py-2" aria-label={isAr ? "ميزان ERP: الصفحة الرئيسية" : "Mizan ERP: home"}>
              <MizanLogo size="lg" locale={locale} />
            </Link>
          </div>

          {/* Desktop Navigation Links */}
          <nav className="hidden lg:flex items-center gap-1.5" aria-label={isAr ? "القائمة الرئيسية" : "Main navigation"}>
            {currentNav.map((link) => {
              const isActive = current === link.href;

              if (link.hasDropdown && link.items) {
                const isOpen = dropdownOpen === link.label;
                return (
                  <div
                    key={link.label}
                    className="relative"
                    onMouseEnter={() => setDropdownOpen(link.label)}
                    onMouseLeave={() => setDropdownOpen(null)}
                  >
                    <Link
                      to={link.href}
                      className={`inline-flex items-center gap-1 px-3.5 py-2 text-sm font-medium rounded-full transition-colors ${
                        isActive
                          ? "text-[#651E2C] font-semibold"
                          : "text-[#55504D] hover:text-[#262321] hover:bg-[#EFE4D6]/60"
                      }`}
                    >
                      <span>{link.label}</span>
                      <ChevronDown
                        className={`h-3.5 w-3.5 transition-transform duration-200 ${
                          isOpen ? "rotate-180" : ""
                        }`}
                      />
                    </Link>

                    {/* Elegant Dropdown Card */}
                    <AnimatePresence>
                      {isOpen && (
                        <motion.div
                          initial={shouldReduceMotion ? false : { opacity: 0, y: 8 }}
                          animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
                          exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 4 }}
                          transition={{ duration: 0.15 }}
                          className="absolute top-full start-0 mt-1 w-64 rounded-xl border border-[#E6DCD2] bg-[#FFFFFF] p-2 shadow-lg z-50"
                        >
                          {link.items.map((subItem) => (
                            <Link
                              key={subItem.href + subItem.label}
                              to={subItem.href}
                              className="flex items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-[#55504D] hover:text-[#651E2C] hover:bg-[#FAF6F0] transition-colors"
                            >
                              <span className="w-1.5 h-1.5 rounded-full bg-[#B86B76]/50" />
                              <span>{subItem.label}</span>
                            </Link>
                          ))}
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>
                );
              }

              return (
                <Link
                  key={link.href}
                  to={link.href}
                  className={`px-3.5 py-2 text-sm font-medium rounded-full transition-colors ${
                    isActive
                      ? "text-[#651E2C] font-semibold"
                      : "text-[#55504D] hover:text-[#262321] hover:bg-[#EFE4D6]/60"
                  }`}
                >
                  {link.label}
                </Link>
              );
            })}
          </nav>

          {/* Right Action Utilities (Language Switcher + Sign In + Get Started) */}
          <div className="flex items-center gap-2 sm:gap-3">
            {/* Search Icon button (Matching Arabic mockup) */}
            <Link
              to="/docs"
              className="hidden sm:flex h-9 w-9 items-center justify-center rounded-full text-[#77716E] hover:text-[#262321] hover:bg-[#EFE4D6]/70 transition-colors"
              title={isAr ? "بحث في التوثيق" : "Search docs"}
              aria-label={isAr ? "البحث في دليل الاستخدام" : "Search the documentation"}
            >
              <Search className="h-4 w-4" />
            </Link>

            {/* Language switcher: the same page in the other language (ADR-016) */}
            <RouterLink
              to={switchTo}
              onClick={rememberLang}
              hrefLang={otherLang}
              lang={otherLang}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-[#DECFC0] bg-[#FAF6F0] text-xs font-medium text-[#262321] hover:bg-[#EFE4D6] transition-colors"
              title={isAr ? "Switch to English" : "التبديل إلى العربية"}
            >
              <Globe className="h-3.5 w-3.5 text-[#651E2C]" aria-hidden="true" />
              <span>{isAr ? "English" : "العربية"}</span>
            </RouterLink>

            {/* Signed-in owner: back to the owner panel + sign out; otherwise sign in + get started */}
            {owner ? (
              <div className="flex items-center gap-2 sm:gap-3">
                <button
                  type="button"
                  onClick={signOutEverywhere}
                  className="hidden sm:inline-flex px-3 py-1.5 text-xs sm:text-sm font-medium text-[#55504D] hover:text-[#262321] transition-colors"
                >
                  {isAr ? "تسجيل الخروج" : "Sign Out"}
                </button>
                <MizanMagnetic>
                  <button
                    type="button"
                    onClick={toPanel}
                    className="inline-flex items-center gap-1.5 whitespace-nowrap px-4 sm:px-5 py-2.5 rounded-full bg-[#651E2C] text-[#FAF6F0] text-xs sm:text-sm font-semibold hover:bg-[#521723] shadow-sm transition-all hover:scale-[1.02]"
                  >
                    <span>{isAr ? "العودة إلى لوحتك" : "Back to your panel"}</span>
                    {isAr ? <ArrowLeft className="h-3.5 w-3.5" /> : <ArrowRight className="h-3.5 w-3.5" />}
                  </button>
                </MizanMagnetic>
              </div>
            ) : (
              <div className="flex items-center gap-2 sm:gap-3">
                <a
                  href={appUrl("owner", "/login")}
                  className="hidden sm:inline-flex px-3 py-1.5 text-xs sm:text-sm font-medium text-[#55504D] hover:text-[#262321] transition-colors"
                >
                  {isAr ? "تسجيل الدخول" : "Sign In"}
                </a>

                <MizanMagnetic>
                  <Link
                    to="/signup"
                    className="inline-flex items-center gap-1.5 whitespace-nowrap px-4 sm:px-5 py-2.5 rounded-full bg-[#651E2C] text-[#FAF6F0] text-xs sm:text-sm font-semibold hover:bg-[#521723] shadow-sm transition-all hover:scale-[1.02]"
                  >
                    <span className="whitespace-nowrap">{isAr ? "جرّب مجانًا" : "Try free"}</span>
                    {isAr ? <ArrowLeft className="h-3.5 w-3.5" /> : <ArrowRight className="h-3.5 w-3.5" />}
                  </Link>
                </MizanMagnetic>
              </div>
            )}

            {/* Mobile Hamburger Button */}
            <button
              onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
              className="flex h-10 w-10 items-center justify-center rounded-lg border border-[#DECFC0] text-[#55504D] hover:bg-[#EFE4D6] lg:hidden"
              aria-label={isAr ? (mobileMenuOpen ? "أغلق القائمة" : "افتح القائمة") : mobileMenuOpen ? "Close menu" : "Open menu"}
              aria-expanded={mobileMenuOpen}
            >
              {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {/* Mobile Navigation Drawer Sheet */}
        <AnimatePresence>
          {mobileMenuOpen && (
            <motion.div
              initial={shouldReduceMotion ? false : { height: 0, opacity: 0 }}
              animate={shouldReduceMotion ? { opacity: 1 } : { height: "auto", opacity: 1 }}
              exit={shouldReduceMotion ? { opacity: 0 } : { height: 0, opacity: 0 }}
              transition={{ duration: 0.2 }}
              className="overflow-hidden border-b border-[#DECFC0] bg-[#FAF6F0] px-4 py-5 lg:hidden"
            >
              <div className="flex flex-col space-y-2">
                {currentNav.map((link) => {
                  const isActive = current === link.href;
                  return (
                    <Link
                      key={link.href}
                      to={link.href}
                      className={`rounded-lg px-3.5 py-2.5 text-sm font-medium transition-colors min-h-[44px] flex items-center ${
                        isActive
                          ? "bg-[#651E2C] text-[#FAF6F0]"
                          : "text-[#55504D] hover:bg-[#EFE4D6] hover:text-[#262321]"
                      }`}
                    >
                      {link.label}
                    </Link>
                  );
                })}

                <div className="pt-3 border-t border-[#DECFC0] flex flex-col gap-2.5">
                  <div className="flex items-center justify-between px-2 py-1">
                    <span className="text-xs text-[#77716E]">{isAr ? "اللغة" : "Language"}</span>
                    <RouterLink
                      to={switchTo}
                      onClick={rememberLang}
                      hrefLang={otherLang}
                      lang={otherLang}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-[#DECFC0] bg-white text-xs font-medium text-[#262321]"
                    >
                      <Globe className="h-3.5 w-3.5 text-[#651E2C]" aria-hidden="true" />
                      <span>{isAr ? "English" : "العربية"}</span>
                    </RouterLink>
                  </div>

                  {owner ? (
                    <>
                      <button
                        type="button"
                        onClick={signOutEverywhere}
                        className="flex min-h-[44px] items-center justify-center rounded-full border border-[#DECFC0] bg-white text-xs font-semibold text-[#262321] hover:bg-[#EFE4D6]"
                      >
                        {isAr ? "تسجيل الخروج" : "Sign Out"}
                      </button>
                      <button
                        type="button"
                        onClick={toPanel}
                        className="flex min-h-[44px] items-center justify-center rounded-full bg-[#651E2C] text-xs font-semibold text-[#FAF6F0] hover:bg-[#521723]"
                      >
                        {isAr ? "العودة إلى لوحتك" : "Back to your panel"}
                      </button>
                    </>
                  ) : (
                    <>
                      <a
                        href={appUrl("owner", "/login")}
                        className="flex min-h-[44px] items-center justify-center rounded-full border border-[#DECFC0] bg-white text-xs font-semibold text-[#262321] hover:bg-[#EFE4D6]"
                      >
                        {isAr ? "تسجيل الدخول" : "Sign In to Mizan"}
                      </a>
                      <Link
                        to="/signup"
                        className="flex min-h-[44px] items-center justify-center rounded-full bg-[#651E2C] text-xs font-semibold text-[#FAF6F0] hover:bg-[#521723]"
                      >
                        {isAr ? `جرّب ${TRIAL_DAYS} يومًا مجانًا` : `Try it free for ${TRIAL_DAYS} days`}
                      </Link>
                    </>
                  )}
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </header>

      {/* 2. Main Page Content with Editorial Page Transition */}
      <motion.main
        id="main-content"
        key={location.pathname}
        variants={pageTransitionVariant}
        initial={pageFrom}
        animate="animate"
        className="flex-1"
      >
        {children}
      </motion.main>

      {/* 3. Official Deep Merlot Luxury Footer (#35151D) matching Image 4 */}
      <footer className="border-t border-[#481822] bg-[#35151D] text-[#E7D6C1]">
        <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8 sm:py-16">
          <div className="grid grid-cols-1 gap-10 md:grid-cols-2 lg:grid-cols-5">
            {/* Col 1 & 2: Brand Identity & Equilibrium Philosophy */}
            <div className="lg:col-span-2 space-y-4">
              <Link to="/" className="inline-flex items-center" aria-label={isAr ? "ميزان ERP: الصفحة الرئيسية" : "Mizan ERP: home"}>
                <MizanLogo size="lg" theme="dark" locale={locale} />
              </Link>
              <p className="text-xs sm:text-sm leading-relaxed text-[#E7D6C1]/80 max-w-sm">
                {isAr
                  ? "المحل والورشة والموقع في نظام واحد: كاشير ومخزون وتذاكر صيانة وموقع بأصنافك."
                  : "The shop, the workshop and the website in one system: a till, stock, repair tickets and a site with your products."}
              </p>

              {/* Security & Reliability Badges */}
              <div className="flex flex-wrap items-center gap-3 pt-2 text-xs text-[#E7D6C1]/90">
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#48151F] border border-white/10">
                  <Lock className="h-3.5 w-3.5 text-[#B86B76]" />
                  {isAr ? "اتصال مشفّر (HTTPS)" : "Encrypted connection (HTTPS)"}
                </span>
              </div>
            </div>

            {/* Col 3: Core Platform Modules */}
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-[#FAF6F0] mb-4">
                {isAr ? "المميزات" : "Features"}
              </h3>
              <ul className="space-y-2.5 text-xs text-[#E7D6C1]/80">
                <li>
                  <Link to="/features" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "موقع لمحلك" : "A website for your shop"}
                  </Link>
                </li>
                <li>
                  <Link to="/features" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "الكاشير والوردية" : "The till and shifts"}
                  </Link>
                </li>
                <li>
                  <Link to="/features" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "الأصناف والمخزون" : "Products and stock"}
                  </Link>
                </li>
                <li>
                  <Link to="/features" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "تذاكر الصيانة" : "Repair tickets"}
                  </Link>
                </li>
                <li>
                  <Link to="/features" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "العملاء والموردون" : "Customers and suppliers"}
                  </Link>
                </li>
                <li>
                  <Link to="/features" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "المصروفات والمرتبات والمحاسبة" : "Expenses, payroll and accounting"}
                  </Link>
                </li>
              </ul>
            </div>

            {/* Col 4: Industry Solutions */}
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-[#FAF6F0] mb-4">
                {isAr ? "نشاطك" : "Your trade"}
              </h3>
              <ul className="space-y-2.5 text-xs text-[#E7D6C1]/80">
                <li>
                  <Link to="/industries" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "الكمبيوتر والإلكترونيات والصيانة" : "Computers, electronics and repairs"}
                  </Link>
                </li>
                <li>
                  <Link to="/industries" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "محلات التجزئة" : "Retail shops"}
                  </Link>
                </li>
                <li>
                  <Link to="/industries" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "الكهرباء والسباكة والدهانات والسيراميك" : "Electrical, plumbing, paint and tiles"}
                  </Link>
                </li>
                <li>
                  <Link to="/industries" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "الصيدليات" : "Pharmacies"}
                  </Link>
                </li>
              </ul>
            </div>

            {/* Col 5: Documentation & Help */}
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-[#FAF6F0] mb-4">
                {isAr ? "المساعدة" : "Help"}
              </h3>
              <ul className="space-y-2.5 text-xs text-[#E7D6C1]/80">
                <li>
                  <Link to="/docs" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "دليل البداية" : "Getting started"}
                  </Link>
                </li>
                <li>
                  <Link to="/pricing" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "الأسعار" : "Prices"}
                  </Link>
                </li>
                <li>
                  <Link to="/contact" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "اطلب من يشرح لك" : "Ask for a walkthrough"}
                  </Link>
                </li>
                <li>
                  <Link to="/about" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "عن ميزان" : "About Mizan"}
                  </Link>
                </li>
                <li>
                  <Link to="/blog" className="hover:text-[#FAF6F0] transition-colors">
                    {isAr ? "المدونة" : "Blog"}
                  </Link>
                </li>
              </ul>
            </div>
          </div>

          {/* Bottom Bar — Hairline top border in Merlot tone */}
          <div className="mt-12 flex flex-col items-center justify-between border-t border-white/10 pt-6 text-xs text-[#E7D6C1]/70 sm:flex-row gap-3">
            <div>
              © {__BUILD_YEAR__} {isAr ? `ميزان ERP · ${BUSINESS.seller.ar}، ${BUSINESS.city.ar}. جميع الحقوق محفوظة.` : `Mizan ERP · ${BUSINESS.seller.en}, ${BUSINESS.city.en}. All rights reserved.`}
            </div>
            <div className="flex flex-wrap items-center justify-center gap-x-5 gap-y-2">
              <Link to="/about" className="hover:text-[#FAF6F0] transition-colors">
                {isAr ? "عن المنصة" : "About"}
              </Link>
              <Link to="/pricing" className="hover:text-[#FAF6F0] transition-colors">
                {isAr ? "الأسعار" : "Pricing"}
              </Link>
              <Link to="/contact" className="hover:text-[#FAF6F0] transition-colors">
                {isAr ? "اتصل بنا" : "Contact"}
              </Link>
              <Link to="/terms" className="hover:text-[#FAF6F0] transition-colors">
                {isAr ? "شروط الاستخدام" : "Terms"}
              </Link>
              <Link to="/privacy" className="hover:text-[#FAF6F0] transition-colors">
                {isAr ? "سياسة الخصوصية" : "Privacy Policy"}
              </Link>
              <Link to="/refund-policy" className="hover:text-[#FAF6F0] transition-colors">
                {isAr ? "الاسترداد والإلغاء" : "Refunds"}
              </Link>
              {ANALYTICS_CONFIGURABLE && (
                <button type="button" onClick={reopenConsent} className="hover:text-[#FAF6F0] transition-colors">
                  {isAr ? "إعدادات الإحصاءات" : "Analytics settings"}
                </button>
              )}
            </div>
          </div>
        </div>
      </footer>
    </div>
  </SmoothScroll>
  );
}

export default MarketingLayout;
