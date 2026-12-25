/**
 * The link in the notice sent to an owner's old address when the email is changed (security,
 * 2026-12-25): undo the change. Shown signed out, since whoever reads that mailbox may not be
 * signed in here. The token rides in the fragment (#t=…), so it reaches no server log; nothing
 * happens until the owner presses the button (mail scanners open links too). Before that, the page
 * says what undoing does, in Arabic and then English, as the notice email does.
 */
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { MizanLogo } from "@/components/MizanLogo";
import { useAuth } from "@/stores/auth";
import { appUrl } from "@/lib/urls";
import { actions } from "@app/lib/data";
import { errorText } from "@app/lib/format";
import { Button, ErrorNote } from "@app/ui";

export function undoToken(hash: string): string {
  return new URLSearchParams(hash.replace(/^#/, "")).get("t") ?? "";
}

type Undone = Awaited<ReturnType<typeof actions.undoEmailChange>>;

/** One language's text, with its own direction; English comes below Arabic. */
function Lang({ lang, children }: { lang: "ar" | "en"; children: ReactNode }) {
  return (
    <div
      lang={lang}
      dir={lang === "ar" ? "rtl" : "ltr"}
      className={`grid gap-2 text-sm text-ink-2 ${lang === "en" ? "border-t border-line pt-4" : ""}`}
    >
      {children}
    </div>
  );
}

const Points = ({ children }: { children: ReactNode }) => <ol className="grid list-decimal gap-1 ps-5">{children}</ol>;

/** The Arabic label, as the (Arabic) sign-in page shows it, inside English text. */
const Forgot = () => <>"Forgot password" (<bdi lang="ar">نسيت كلمة المرور</bdi>)</>;

export default function EmailUndo() {
  const [token] = useState(() => undoToken(window.location.hash));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Undone | null>(null);

  async function undo() {
    setBusy(true);
    setError(null);
    try {
      const r = await actions.undoEmailChange(token);
      useAuth.getState().logout(); // every session ended, this browser's too
      setDone(r);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-dvh place-items-center bg-paper px-4 py-10" dir="rtl">
      <div className="w-full max-w-md">
        <a href={appUrl("website", "/")} className="mb-8 flex justify-center" aria-label="ميزان">
          <MizanLogo size="md" />
        </a>
        <div className="grid gap-4 rounded-2xl border border-line bg-card p-6 shadow-sm">
          <h1 className="text-xl font-bold text-ink">
            التراجع عن تغيير البريد الإلكتروني
            <span lang="en" dir="ltr" className="mt-1 block text-sm font-semibold text-ink-2">Undo the email change</span>
          </h1>
          {done ? (
            <>
              <Lang lang="ar">
                <p>
                  عاد بريد حسابك إلى <span className="code" dir="ltr">{done.email}</span>، وانتهت كل الجلسات المفتوحة في لوحة المالك ومساحات العمل.
                </p>
                {done.new_password_needed ? (
                  <p>
                    من غيّر بريدك كان يعرف كلمة مرورك، فأوقفناها. اختر كلمة مرور جديدة الآن من «نسيت كلمة المرور»؛ نرسل رمزها إلى هذا البريد.
                    لا تعمل حسابات دخولك إلى مساحات العمل حتى تفعل ذلك.
                  </p>
                ) : (
                  <p>كلمة مرور هذا الحساب لم تتغير لأنه مرتبط بحساب في فريق ميزان. إن ظننت أن أحدًا عرفها فاطلب من زميل في الفريق أن يغيّرها.</p>
                )}
              </Lang>
              <Lang lang="en">
                <p>
                  Your account's email is back to <span className="code">{done.email}</span>, and every open session in the owner panel and
                  the workspaces has ended.
                </p>
                {done.new_password_needed ? (
                  <p>
                    Whoever changed your email knew your password, so we turned it off. Choose a new password now with <Forgot />; we'll
                    send its code to this address. Your workspace (ERP) logins stay off until you do.
                  </p>
                ) : (
                  <p>
                    This account's password hasn't changed, because it's linked to an account on the Mizan team. If you think someone knows
                    it, ask a teammate to change it.
                  </p>
                )}
              </Lang>
              {done.new_password_needed && (
                <Link to={`/login?forgot=1&login=${encodeURIComponent(done.login)}`}>
                  <Button variant="primary" className="w-full">
                    اختر كلمة مرور جديدة · <span lang="en" dir="ltr">Choose a new password</span>
                  </Button>
                </Link>
              )}
            </>
          ) : !token ? (
            <ErrorNote>
              <span lang="ar" dir="rtl" className="block">الرابط ناقص. افتحه كما وصلك في رسالة البريد.</span>
              <span lang="en" dir="ltr" className="block">This link is incomplete. Open it exactly as it arrived in the email.</span>
            </ErrorNote>
          ) : (
            <>
              <Lang lang="ar">
                <p>
                  طُلب تغيير البريد الإلكتروني لحسابك على ميزان. إن لم تكن أنت من طلبه فتراجع عنه، فيعود حسابك إلى البريد الذي وصلك عليه هذا
                  الرابط. عند التراجع:
                </p>
                <Points>
                  <li>يُسجَّل خروجك من كل مكان: لوحة المالك وكل مساحات العمل.</li>
                  <li>تختار كلمة مرور جديدة من «نسيت كلمة المرور»، ويصل رمزها إلى ذلك البريد (الحسابات المرتبطة بفريق ميزان تحتفظ بكلمة مرورها).</li>
                  <li>لا تعمل حسابات دخولك إلى مساحات العمل حتى تفعل ذلك، لأنها تستخدم كلمة المرور نفسها.</li>
                </Points>
              </Lang>
              <Lang lang="en">
                <p>
                  Someone asked to change the email address of your Mizan account. If it wasn't you, undo it, and your account goes back to the
                  address this link was sent to. When you undo:
                </p>
                <Points>
                  <li>You'll be signed out everywhere: the owner panel and every workspace.</li>
                  <li>
                    You'll set a new password with <Forgot /> on the sign-in page; the code goes to that address (accounts linked to the
                    Mizan team keep their password).
                  </li>
                  <li>Your workspace (ERP) logins stop working until then, because they share this password.</li>
                </Points>
              </Lang>
              {error && <ErrorNote>{error}</ErrorNote>}
              <Button variant="primary" size="lg" busy={busy} onClick={undo}>
                تراجع عن التغيير · <span lang="en" dir="ltr">Undo the change</span>
              </Button>
            </>
          )}
        </div>
      </div>
    </main>
  );
}
