/**
 * The link in the notice sent to an owner's old address when the email is changed (security,
 * 2026-12-25): undo the change. Shown signed out, since whoever reads that mailbox may not be
 * signed in here. The token rides in the fragment (#t=…), so it reaches no server log; nothing
 * happens until the owner presses the button (mail scanners open links too).
 */
import { useState } from "react";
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
          <h1 className="text-xl font-bold text-ink">التراجع عن تغيير البريد الإلكتروني</h1>
          {done ? (
            <>
              <p className="text-sm text-ink-2">
                عاد بريد حسابك إلى <span className="code" dir="ltr">{done.email}</span>، وانتهت كل الجلسات المفتوحة في لوحة المالك ومساحات العمل.
              </p>
              {done.new_password_needed ? (
                <>
                  <p className="text-sm text-ink-2">من غيّر بريدك كان يعرف كلمة مرورك، فأوقفناها. اختر كلمة مرور جديدة الآن؛ نرسل رمزها إلى بريدك.</p>
                  <Link to={`/login?forgot=1&login=${encodeURIComponent(done.login)}`}>
                    <Button variant="primary" className="w-full">اختر كلمة مرور جديدة</Button>
                  </Link>
                </>
              ) : (
                <p className="text-sm text-ink-2">
                  كلمة مرور هذا الحساب لم تتغير لأنه مرتبط بحساب في فريق ميزان. إن ظننت أن أحدًا عرفها فاطلب من زميل في الفريق أن يغيّرها.
                </p>
              )}
            </>
          ) : !token ? (
            <ErrorNote>الرابط ناقص. افتحه كما وصلك في رسالة البريد.</ErrorNote>
          ) : (
            <>
              <p className="text-sm text-ink-2">
                طُلب تغيير البريد الإلكتروني لحسابك على ميزان. إن لم تكن أنت من طلبه فتراجع عنه: يعود حسابك إلى بريدك هذا،
                وتنتهي كل الجلسات المفتوحة، ثم تختار كلمة مرور جديدة.
              </p>
              {error && <ErrorNote>{error}</ErrorNote>}
              <Button variant="primary" size="lg" busy={busy} onClick={undo}>تراجع عن التغيير</Button>
            </>
          )}
        </div>
      </div>
    </main>
  );
}
