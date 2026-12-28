import { useEffect, useRef, useState } from "react";
import { Link as RouterLink, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Link } from "@app/seo/LocaleLink";
import { localizeHref } from "@app/seo/paths";
import {
  User as UserIcon,
  AtSign,
  Lock,
  Mail,
  Phone,
  ArrowRight,
  ArrowLeft,
  Globe,
  Check,
} from "lucide-react";
import { Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { sound } from "@/lib/sound";
import { MizanLogo } from "@/components/MizanLogo";
import { useTranslation } from "@/i18n";
import { appUrl } from "@/lib/urls";
import { ALL_ACTIVITIES, TRIAL_SUMMARY } from "@/lib/plans";
import { toOwnerPanel, useOwner } from "@app/lib/ownerSession";
import { track } from "@app/analytics";
import { ConsentBanner } from "@app/analytics/ConsentBanner";
import { accountDraft, keepAccount } from "./signupDraft";

type Box = "username" | "email" | "phone";

export default function SignupPage() {
  const { locale, dir } = useTranslation();
  const isAr = locale === "ar";

  const [draft] = useState(accountDraft);

  const [fullName, setFullName] = useState(draft.full_name ?? "");
  const [username, setUsername] = useState(draft.username ?? "");
  const [email, setEmail] = useState(draft.email ?? "");
  const [phone, setPhone] = useState(draft.phone ?? "");
  const [password, setPassword] = useState(draft.password ?? "");
  const [busy, setBusy] = useState(false);
  // What is wrong is said under its own box; the last step sends here with the one that was taken.
  const sentBack = (useLocation().state as { taken?: "username" | "email" } | null)?.taken;
  const TAKEN = {
    username: isAr ? "اسم المستخدم محجوز. اختر اسمًا آخر." : "This username is taken. Choose another.",
    email: isAr ? "هذا البريد مسجّل لحساب آخر. سجّل الدخول، أو اكتب بريدًا آخر." : "This email has an account already. Sign in, or use another email.",
  };
  const [wrong, setWrong] = useState<Partial<Record<Box, string>>>(sentBack ? { [sentBack]: TAKEN[sentBack] } : {});
  const typing = useRef(username);
  const say = (box: Box, text: string | null) => setWrong((w) => ({ ...w, [box]: text ?? undefined }));
  useEffect(() => {
    if (sentBack) document.getElementById(`reg-${sentBack}`)?.focus();
  }, [sentBack]);
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  // A signed-in owner adds workspaces and picks plans in their panel, not by signing up again (#79).
  const owner = useOwner();
  useEffect(() => {
    if (owner) toOwnerPanel();
  }, [owner]);

  const setSignupDraft = () => useAuth.setState({});

  const usernameShape = (name: string) => (/^[\w.\-]{3,64}$/u.test(name) ? null
    : isAr ? "3 حروف على الأقل: حروف إنجليزية وأرقام و . _ - فقط." : "At least 3 characters: English letters, digits and . _ - only.");

  /** Asked as soon as the box is left. No answer, or a slow one, stops nobody: the last step asks again. */
  async function checkUsername(): Promise<string | null> {
    const name = username;
    let text = usernameShape(name);
    if (!text) {
      const answer = await Promise.race([
        api.get<{ free: boolean }>("/platform/signup/username", { username: name }).catch(() => null),
        new Promise<null>((done) => { setTimeout(() => done(null), 4000); }),
      ]);
      if (answer && !answer.free) text = TAKEN.username;
    }
    if (typing.current === name) say("username", text);
    return text;
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    const found: Partial<Record<Box, string>> = {};
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())) {
      found.email = isAr ? "اكتب بريدًا إلكترونيًا صحيحًا؛ نرسل إليه رمز التأكيد والإيصالات." : "Enter a valid email; we send the confirmation code and receipts to it.";
    }
    if (!/^\+?[0-9 ]{8,20}$/.test(phone.trim())) {
      found.phone = isAr ? "اكتب رقم هاتف صحيحًا (أرقام فقط، مثل 01001234567)." : "Enter a valid phone number (digits only, e.g. 01001234567).";
    }
    found.username = (await checkUsername()) ?? undefined;
    setWrong(found);
    setBusy(false);
    const first = (["username", "email", "phone"] as const).find((box) => found[box]);
    if (first) {
      sound.error();
      document.getElementById(`reg-${first}`)?.focus();
      return;
    }
    sound.click();
    keepAccount({ full_name: fullName, username, password, email: email.trim(), phone: phone.trim() });
    setSignupDraft();
    track("signup_start");
    // A ?sector= link opens the setup step on its activity.
    const sector = searchParams.get("sector");
    const setup = localizeHref("/onboarding", locale);
    navigate(sector ? `${setup}?${new URLSearchParams({ sector })}` : setup);
  }

  const wrongIn = (box: Box) => (wrong[box]
    ? <p id={`reg-${box}-wrong`} role="alert" className="text-xs font-medium text-[#A32A35]">{wrong[box]}</p> : null);

  return (
    <div
      dir={dir}
      className={`min-h-screen grid grid-cols-1 content-start lg:content-normal lg:grid-cols-12 bg-[#FAF6F0] text-[#262321] ${
        isAr ? "font-body" : "font-sans"
      }`}
    >
      {/* ── LEFT PANEL: Deep Merlot Architectural Brand Cover (#35151D). On a phone it dissolves
          (`contents`): its header stays on top, the form comes next, its words go under the form. ── */}
      <div className="contents lg:col-span-5 lg:flex lg:flex-col lg:justify-between lg:relative lg:overflow-hidden lg:border-e lg:border-[#481822] lg:bg-[#35151D] lg:p-16 text-[#FAF6F0] hero-concentric-arcs">
        {/* Top Header */}
        <div className="order-1 lg:order-none flex items-center justify-between z-10 bg-[#35151D] px-5 py-3 sm:px-8 lg:bg-transparent lg:p-0">
          <Link to="/" aria-label={isAr ? "ميزان ERP: الصفحة الرئيسية" : "Mizan ERP: home"}>
            <MizanLogo size="lg" theme="dark" locale={locale} />
          </Link>
          <RouterLink
            to={isAr ? "/en/signup" : "/signup"}
            hrefLang={isAr ? "en" : "ar"}
            lang={isAr ? "en" : "ar"}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-white/15 bg-white/5 text-xs text-[#E7D6C1] hover:bg-white/10 transition-colors"
          >
            <Globe className="h-3.5 w-3.5 text-[#D4626E]" aria-hidden="true" />
            <span>{isAr ? "English" : "العربية"}</span>
          </RouterLink>
        </div>

        {/* Center Brand Statement matching Image 4 */}
        <div className="order-3 lg:order-none mx-4 w-auto max-w-md space-y-4 rounded-3xl bg-[#35151D] p-6 text-center z-10 sm:mx-auto sm:w-full lg:my-auto lg:max-w-sm lg:rounded-none lg:bg-transparent lg:px-0 lg:py-12">
          <div className="hidden justify-center mb-6 lg:flex">
            <div className="p-4 rounded-3xl bg-white/5 border border-white/10 shadow-2xl backdrop-blur-md">
              <MizanLogo size="xl" variant="icon" theme="dark" />
            </div>
          </div>

          <h2
            className={`text-2xl sm:text-3xl lg:text-4xl font-normal text-[#FAF6F0] tracking-tight leading-snug ${
              isAr ? "font-serif-ar" : "font-serif-en"
            }`}
          >
            {isAr ? "المحل والورشة والموقع" : "The shop, the workshop"}
            <br />
            <span className="italic text-[#D4626E]">
              {isAr ? "في نظام واحد." : "and the website, in one system."}
            </span>
          </h2>

          <p className="text-xs sm:text-sm text-[#E7D6C1]/80 leading-relaxed font-light">
            {isAr ? `${TRIAL_SUMMARY.ar} ${ALL_ACTIVITIES.ar}.` : `${TRIAL_SUMMARY.en} ${ALL_ACTIVITIES.en}.`}
          </p>

          <div className="pt-4 flex flex-col gap-2 text-start text-xs text-[#E7D6C1]/90 bg-white/5 p-4 rounded-2xl border border-white/10">
            <div className="flex items-center gap-2">
              <Check className="h-4 w-4 text-[#27835C] shrink-0" />
              <span>{isAr ? "موقع بأصنافك وأسعارك" : "A website with your products and prices"}</span>
            </div>
            <div className="flex items-center gap-2">
              <Check className="h-4 w-4 text-[#27835C] shrink-0" />
              <span>{isAr ? "كاشير بالباركود ومخزون لكل فرع" : "A barcode till, and stock for each branch"}</span>
            </div>
            <div className="flex items-center gap-2">
              <Check className="h-4 w-4 text-[#27835C] shrink-0" />
              <span>{isAr ? "دعم فني عبر واتساب والهاتف" : "Support over WhatsApp and phone"}</span>
            </div>
          </div>
        </div>

        <ConsentBanner inPage className="hidden lg:block lg:mb-6 z-10" />

        {/* Bottom Status */}
        <div className="hidden pt-6 border-t border-white/10 lg:flex items-center justify-between text-xs text-[#E7D6C1]/60 z-10 font-mono">
          <span>© {__BUILD_YEAR__} Mizan ERP</span>
          <span className="flex items-center gap-1.5 text-[#27835C]">
            <span className="w-1.5 h-1.5 rounded-full bg-[#27835C]" />
            <span>{isAr ? "تسجيل آمن ومشفر" : "Secure Registration"}</span>
          </span>
        </div>
      </div>

      {/* ── RIGHT PANEL: Warm Ivory Form Area (#FAF6F0) ── */}
      <div className="order-2 lg:order-none lg:col-span-7 flex items-center justify-center p-4 sm:p-12 lg:p-16">
        <div className="w-full max-w-md space-y-6 sm:space-y-8 bg-[#FFFFFF] p-5 sm:p-10 rounded-3xl border border-[#DECFC0] shadow-xl">
          <div className="space-y-2 text-start">
            <h1
              className={`text-2xl sm:text-3xl font-semibold text-[#262321] tracking-tight ${
                isAr ? "font-serif-ar" : "font-serif-en"
              }`}
            >
              {isAr ? "إنشاء حساب جديد" : "Create Your Account"}
            </h1>
            <p className="text-xs sm:text-sm text-[#77716E]">
              {isAr
                ? "خطوة واحدة فقط وسنساعدك في تجهيز مساحة عمل شركتك واختيار الوحدات."
                : "Step 1 of 2: Create your admin credentials to setup your workspace."}
            </p>
          </div>

          <form onSubmit={submit} className="space-y-4">
            <div className="space-y-1.5 text-start">
              <label htmlFor="reg-fullname" className="text-xs font-semibold text-[#262321]">
                {isAr ? "الاسم الكامل" : "Full Name"}
              </label>
              <div className="relative">
                <UserIcon className="absolute top-1/2 -translate-y-1/2 start-3.5 h-4 w-4 text-[#77716E]" />
                <input
                  id="reg-fullname"
                  type="text"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  required
                  autoFocus={!sentBack}
                  autoComplete="name"
                  placeholder={isAr ? "مثال: م. أحمد كمال" : "e.g. John Doe"}
                  className="w-full rounded-xl border border-[#DECFC0] bg-[#FAF6F0] py-2.5 ps-10 pe-3 text-sm text-[#262321] placeholder:text-[#77716E]/70 aria-invalid:border-[#A32A35] focus:border-[#651E2C] focus:bg-[#FFFFFF] focus:outline-none transition-colors"
                />
              </div>
            </div>

            <div className="space-y-1.5 text-start">
              <label htmlFor="reg-username" className="text-xs font-semibold text-[#262321]">
                {isAr ? "اسم المستخدم أو المعرف" : "Username"}
              </label>
              <div dir="ltr" className="relative">
                <AtSign className="absolute top-1/2 -translate-y-1/2 start-3.5 h-4 w-4 text-[#77716E]" />
                <input
                  id="reg-username"
                  type="text"
                  value={username}
                  onChange={(e) => { typing.current = e.target.value; setUsername(e.target.value); say("username", null); }}
                  aria-invalid={!!wrong.username || undefined}
                  aria-describedby={wrong.username ? "reg-username-wrong" : undefined}
                  onBlur={() => { if (username) void checkUsername(); }}
                  required
                  autoComplete="username"
                  placeholder="ahmed_kamal"
                  className="w-full rounded-xl border border-[#DECFC0] bg-[#FAF6F0] py-2.5 ps-10 pe-3 text-sm text-[#262321] placeholder:text-[#77716E]/70 aria-invalid:border-[#A32A35] focus:border-[#651E2C] focus:bg-[#FFFFFF] focus:outline-none transition-colors font-mono"
                />
              </div>
              {wrongIn("username")}
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5 text-start">
                <label htmlFor="reg-email" className="text-xs font-semibold text-[#262321]">
                  {isAr ? "البريد الإلكتروني" : "Email"}
                </label>
                <div dir="ltr" className="relative">
                  <Mail className="absolute top-1/2 -translate-y-1/2 start-3.5 h-4 w-4 text-[#77716E]" />
                  <input
                    id="reg-email"
                    type="email"
                    value={email}
                    onChange={(e) => { setEmail(e.target.value); say("email", null); }}
                    aria-invalid={!!wrong.email || undefined}
                    aria-describedby={wrong.email ? "reg-email-wrong" : undefined}
                    required
                    autoComplete="email"
                    placeholder="name@example.com"
                    className="w-full rounded-xl border border-[#DECFC0] bg-[#FAF6F0] py-2.5 ps-10 pe-3 text-sm text-start text-[#262321] placeholder:text-[#77716E]/70 aria-invalid:border-[#A32A35] focus:border-[#651E2C] focus:bg-[#FFFFFF] focus:outline-none transition-colors"
                  />
                </div>
                {wrongIn("email")}
              </div>
              <div className="space-y-1.5 text-start">
                <label htmlFor="reg-phone" className="text-xs font-semibold text-[#262321]">
                  {isAr ? "رقم الهاتف" : "Phone"}
                </label>
                <div dir="ltr" className="relative">
                  <Phone className="absolute top-1/2 -translate-y-1/2 start-3.5 h-4 w-4 text-[#77716E]" />
                  <input
                    id="reg-phone"
                    type="tel"
                    inputMode="tel"
                    value={phone}
                    onChange={(e) => { setPhone(e.target.value); say("phone", null); }}
                    aria-invalid={!!wrong.phone || undefined}
                    aria-describedby={wrong.phone ? "reg-phone-wrong" : undefined}
                    required
                    autoComplete="tel"
                    placeholder="01001234567"
                    className="w-full rounded-xl border border-[#DECFC0] bg-[#FAF6F0] py-2.5 ps-10 pe-3 text-sm text-start text-[#262321] placeholder:text-[#77716E]/70 aria-invalid:border-[#A32A35] focus:border-[#651E2C] focus:bg-[#FFFFFF] focus:outline-none transition-colors"
                  />
                </div>
                {wrongIn("phone")}
              </div>
              <p className="-mt-2 text-[11px] text-[#77716E] sm:col-span-2">
                {isAr ? "نرسل إلى بريدك رمز تأكيد، وإيصالات الدفع، ورمز استعادة كلمة المرور إن نسيتها." : "We email you a confirmation code, payment receipts, and a reset code if you forget your password."}
              </p>
            </div>

            <div className="space-y-1.5 text-start">
              <label htmlFor="reg-password" className="text-xs font-semibold text-[#262321]">
                {isAr ? "كلمة المرور" : "Password"}
              </label>
              <div dir="ltr" className="relative">
                <Lock className="absolute top-1/2 -translate-y-1/2 start-3.5 h-4 w-4 text-[#77716E]" />
                <input
                  id="reg-password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  minLength={6}
                  autoComplete="new-password"
                  placeholder="••••••••"
                  className="w-full rounded-xl border border-[#DECFC0] bg-[#FAF6F0] py-2.5 ps-10 pe-3 text-sm text-[#262321] placeholder:text-[#77716E]/70 aria-invalid:border-[#A32A35] focus:border-[#651E2C] focus:bg-[#FFFFFF] focus:outline-none transition-colors"
                />
              </div>
              <span className="text-[11px] text-[#77716E]">
                {isAr ? "يجب أن تحتوي على 6 خانات على الأقل" : "Must be at least 6 characters"}
              </span>
            </div>

            <button
              type="submit"
              disabled={busy}
              className="w-full rounded-full bg-[#651E2C] hover:bg-[#521723] text-[#FAF6F0] py-3.5 text-sm font-semibold shadow-md transition-all flex items-center justify-center gap-2 hover:scale-[1.01] disabled:opacity-50 mt-2"
            >
              {busy ? (
                <Spinner className="size-4" />
              ) : (
                <>
                  <span>{isAr ? "متابعة لتجهيز المنشأة" : "Continue to Workspace Setup"}</span>
                  {isAr ? <ArrowLeft className="h-4 w-4" /> : <ArrowRight className="h-4 w-4" />}
                </>
              )}
            </button>
            <p className="text-center text-[11px] leading-relaxed text-[#77716E]">
              {isAr ? "بإنشاء الحساب فإنك توافق على " : "By creating an account you agree to the "}
              <Link to="/terms" target="_blank" className="font-semibold text-[#651E2C] hover:underline">
                {isAr ? "شروط الاستخدام" : "Terms of Service"}
              </Link>
              {isAr ? " و" : " and "}
              <Link to="/privacy" target="_blank" className="font-semibold text-[#651E2C] hover:underline">
                {isAr ? "سياسة الخصوصية" : "Privacy Policy"}
              </Link>
              .
            </p>
          </form>

          <div className="pt-4 border-t border-[#E6DCD2] text-center text-xs text-[#77716E]">
            <span>{isAr ? "لديك حساب بالفعل؟" : "Already have an account?"} </span>
            <a href={appUrl("owner", "/login")} className="font-semibold text-[#651E2C] hover:underline">
              {isAr ? "تسجيل الدخول" : "Sign In"}
            </a>
          </div>
        </div>
      </div>
      <ConsentBanner inPage className="order-4 mx-4 my-4 max-w-md sm:mx-auto sm:w-full lg:hidden" />
    </div>
  );
}
