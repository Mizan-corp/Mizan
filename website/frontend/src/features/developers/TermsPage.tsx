/** The developer terms, readable without an account; accepting happens at signup or in the portal's Account page. */
import { Link } from "react-router-dom";
import { Scale } from "lucide-react";
import { DevHeader } from "./DevHeader";
import { useDevI18n } from "./i18n";
import { devPath } from "./paths";
import { DEVELOPER_TERMS, TERMS_EFFECTIVE, TERMS_VERSION, type TermsBlock } from "./terms";

function Blocks({ blocks }: { blocks: TermsBlock[] }) {
  return (
    <>
      {blocks.map((b, i) =>
        typeof b === "string" ? (
          <p key={i}>{b}</p>
        ) : (
          <ul key={i} className="list-disc space-y-1.5 ps-5 marker:text-[#B86B76]">
            {b.list.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        ),
      )}
    </>
  );
}

export default function TermsPage() {
  const { t, locale, dir } = useDevI18n();
  const doc = DEVELOPER_TERMS[locale];
  return (
    <div dir={dir} className="min-h-screen bg-[#FAF6F0] font-body text-[#262321]">
      <DevHeader />
      <main className="mx-auto max-w-3xl px-4 py-12 sm:px-6">
        <header>
          <div className="inline-flex items-center gap-2 rounded-full border border-[#E7D6C1] bg-white/80 px-3.5 py-1 text-xs font-semibold text-[#651E2C]">
            <Scale className="size-3.5 text-[#B86B76]" />
            {t("Developer terms", "شروط المطورين")}
          </div>
          <h1 className="mt-4 font-display text-3xl leading-tight tracking-tight sm:text-4xl">{doc.title}</h1>
          <p className="mt-2 text-sm text-muted-foreground">{doc.intro}</p>
          <p className="mt-2 text-xs text-muted-foreground">
            {t("Version", "الإصدار")} <span dir="ltr">{TERMS_VERSION}</span> · {t("in force from", "ساري من")} <span dir="ltr">{TERMS_EFFECTIVE}</span>
          </p>
        </header>
        <div className="mt-8 space-y-6">
          {doc.sections.map((s) => (
            <section key={s.id} className="rounded-2xl border border-[#E7D6C1] bg-card p-5 shadow-xs sm:p-6">
              <h2 className="font-display text-lg">{s.title}</h2>
              <div className="mt-3 space-y-3 text-sm leading-relaxed text-foreground/90">
                <Blocks blocks={s.blocks} />
              </div>
            </section>
          ))}
        </div>
        <p className="mt-8 text-center text-sm text-muted-foreground">
          {t("Publishing needs your yes to these terms: at sign-up, or later from", "النشر يتطلب موافقتك على هذه الشروط: عند إنشاء الحساب، أو لاحقًا من")}{" "}
          <Link to={devPath("/portal/account")} className="font-semibold text-[#651E2C] hover:underline">
            {t("your account page", "صفحة حسابك")}
          </Link>
          .
        </p>
      </main>
    </div>
  );
}
