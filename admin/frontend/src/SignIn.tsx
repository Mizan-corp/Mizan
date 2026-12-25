import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import QRCode from "qrcode";
import { MizanLogo } from "@/components/MizanLogo";
import { ApiError, api } from "@/lib/api";
import { useAuth, type User } from "@/stores/auth";
import { errorText } from "@app/lib/format";
import { Button, ErrorNote, Field, Input } from "@app/ui";
import { toast } from "sonner";

export type Session = User & { csrf_token: string; two_step?: boolean };
type Setup = { secret: string; otpauth: string };
type Answer = Session & { recovery_codes_left?: number; setup?: Setup | null };
type Stage =
  | { kind: "password" }
  | { kind: "code" }
  | { kind: "email"; to: string; note?: string }
  | { kind: "setup"; setup: Setup; session: Session }
  | { kind: "saved"; codes: string[]; session: Session };

/** Ten one-time recovery codes, shown once (sign-in set-up, and new ones from the Team page). */
export function RecoveryCodes({ codes }: { codes: string[] }) {
  return (
    <div>
      <ol className="code grid grid-cols-2 gap-x-6 gap-y-1.5 rounded-lg border border-line bg-paper px-4 py-3 text-sm">
        {codes.map((c) => (
          <li key={c}>{c}</li>
        ))}
      </ol>
      <Button size="sm" className="mt-2" onClick={() => navigator.clipboard?.writeText(codes.join("\n")).then(() => toast.success("Copied"))}>
        Copy the codes
      </Button>
    </div>
  );
}

/** An authenticator app's key: the QR code to scan, and the key to type instead. */
export function AppKey({ setup }: { setup: Setup }) {
  const [qr, setQr] = useState<string | null>(null);
  useEffect(() => {
    QRCode.toDataURL(setup.otpauth, { margin: 1, width: 200 }).then(setQr, () => setQr(null));
  }, [setup.otpauth]);
  return (
    <div className="mb-4 grid place-items-center gap-2">
      {qr ? <img src={qr} alt="QR code for your authenticator app" width={200} height={200} className="rounded-lg border border-line" /> : <div className="size-[200px]" />}
      <div className="text-center text-xs text-mute">
        Or enter this key:
        <div className="code mt-0.5 select-all text-ink-2">{setup.secret.match(/.{1,4}/g)?.join(" ")}</div>
      </div>
    </div>
  );
}

function Card({ title, lead, children, onSubmit }: { title: string; lead: ReactNode; children: ReactNode; onSubmit?: (e: FormEvent) => void }) {
  return (
    <div className="grid min-h-svh place-items-center bg-rail px-4">
      <form onSubmit={onSubmit} className="w-full max-w-sm rounded-2xl border border-line bg-card p-7 shadow-xl">
        <div className="mb-6">
          <div className="mb-5 flex items-center gap-2.5">
            <MizanLogo size="md" variant="icon" />
            <div className="leading-tight">
              <div className="font-bold text-ink">Mizan</div>
              <div className="text-xs text-mute">Admin panel</div>
            </div>
          </div>
          <h1 className="mt-1 text-xl font-bold tracking-[-0.02em] text-ink">{title}</h1>
          <p className="mt-1 text-[13px] text-mute">{lead}</p>
        </div>
        {children}
      </form>
    </div>
  );
}

export default function SignIn({ notice, onSignedIn }: { notice?: string; onSignedIn: (session: Session) => void }) {
  const [stage, setStage] = useState<Stage>({ kind: "password" });
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(notice ?? null);

  async function run(work: () => Promise<void>, signOutOnError = true) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      if (signOutOnError) {
        useAuth.getState().logout();
        // The ten minutes after the password ran out, or the challenge was used: start again.
        if (err instanceof ApiError && err.status === 401) setStage({ kind: "password" });
      }
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  // The password first. The API answers with a short-lived httpOnly challenge cookie and the second
  // step to show: the app's code, or (no app yet) a code emailed to the staff address. The session
  // cookie comes only after it (E1-12).
  const submitPassword = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const next = await api.post<{ step: "code" } | { step: "email"; to: string; sent: boolean; detail?: string }>("/auth/login", { username, password });
      setPassword("");
      setCode("");
      setStage(next.step === "email" ? { kind: "email", to: next.to, note: next.sent ? undefined : next.detail } : { kind: "code" });
    });
  };

  const submitCode = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const { recovery_codes_left, ...session } = await api.post<Answer>("/auth/login/code", { code });
      if (recovery_codes_left !== undefined)
        toast.warning(`You used a recovery code. ${recovery_codes_left} left: make new ones on the Team page.`, { duration: 12000 });
      onSignedIn(session);
    });
  };

  const submitEmailCode = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const { setup, ...session } = await api.post<Answer>("/auth/login/email-code", { code });
      setCode("");
      if (setup) return setStage({ kind: "setup", setup, session });
      onSignedIn(session);
    });
  };

  const resend = () =>
    run(async () => {
      const { to } = await api.post<{ to: string }>("/auth/login/email-code/send");
      setStage({ kind: "email", to });
      toast.success(`A new code is on its way to ${to}`);
    });

  // Signed in by email: the session is set; its CSRF token goes to the store now, so the set-up's
  // write carries it, and the page opens only when the admin chooses.
  const turnOn = (e: FormEvent) => {
    e.preventDefault();
    if (stage.kind !== "setup") return;
    const { session } = stage;
    run(async () => {
      useAuth.setState({ csrf: session.csrf_token });
      const { recovery_codes } = await api.post<{ recovery_codes: string[] }>("/auth/two-step/enable", { code });
      setStage({ kind: "saved", codes: recovery_codes, session: { ...session, two_step: true } });
    }, false);
  };

  const later = (session: Session) => {
    toast.warning("Until you set up an authenticator app, every sign-in needs a code from your email. Set it up on the Team page.", { duration: 12000 });
    onSignedIn(session);
  };

  const startOver = (
    <button type="button" className="mt-3 w-full text-center text-[13px] text-mute hover:text-ink" onClick={() => setStage({ kind: "password" })}>
      Start over
    </button>
  );
  const codeField = (hint?: string) => (
    <Field label="Code" hint={hint}>
      <Input autoComplete="one-time-code" autoFocus required minLength={6} maxLength={24} spellCheck={false} value={code} onChange={(e) => setCode(e.target.value)} />
    </Field>
  );

  if (stage.kind === "saved")
    return (
      <Card title="Save your recovery codes" lead="Each one signs you in once if you lose your phone. They are not shown again.">
        <RecoveryCodes codes={stage.codes} />
        <Button variant="primary" className="mt-6 w-full" onClick={() => onSignedIn(stage.session)}>
          I saved them, continue
        </Button>
      </Card>
    );

  if (stage.kind === "setup")
    return (
      <Card
        onSubmit={turnOn}
        title="Set up your authenticator app"
        lead="Scan this with an authenticator app (Google Authenticator, 1Password, Authy…), then type the 6-digit code it shows. From then on, you sign in with its codes instead of email."
      >
        <AppKey setup={stage.setup} />
        {codeField()}
        {error && <ErrorNote>{error}</ErrorNote>}
        <Button type="submit" variant="primary" busy={busy} className="mt-6 w-full">
          Turn it on
        </Button>
        <button type="button" className="mt-3 w-full text-center text-[13px] text-mute hover:text-ink" onClick={() => later(stage.session)}>
          Later
        </button>
      </Card>
    );

  if (stage.kind === "email")
    return (
      <Card onSubmit={submitEmailCode} title="Check your email" lead={<>We sent a 6-digit code to <span className="code">{stage.to}</span>, your staff address. It works once, for 15 minutes.</>}>
        {stage.note && <p className="mb-3 text-[13px] text-mute">{stage.note} The code we sent before still works.</p>}
        {codeField()}
        {error && <ErrorNote>{error}</ErrorNote>}
        <Button type="submit" variant="primary" busy={busy} className="mt-6 w-full">
          Sign in
        </Button>
        <button type="button" className="mt-3 w-full text-center text-[13px] text-mute hover:text-ink" onClick={resend}>
          Send a new code
        </button>
        {startOver}
      </Card>
    );

  if (stage.kind === "code")
    return (
      <Card onSubmit={submitCode} title="Enter your code" lead="The 6-digit code from your authenticator app.">
        {codeField("Lost your phone? Type one of your recovery codes instead.")}
        {error && <ErrorNote>{error}</ErrorNote>}
        <Button type="submit" variant="primary" busy={busy} className="mt-6 w-full">
          Sign in
        </Button>
        {startOver}
      </Card>
    );

  return (
    <Card
      onSubmit={submitPassword}
      title="Sign in to manage the platform"
      lead="For the Mizan team. Business owners sign in to their owner account instead."
    >
      <div className="grid gap-4">
        <Field label="Username">
          <Input autoComplete="username" autoFocus required value={username} onChange={(e) => setUsername(e.target.value)} />
        </Field>
        <Field label="Password">
          <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
      <Button type="submit" variant="primary" busy={busy} className="mt-6 w-full">
        Continue
      </Button>
    </Card>
  );
}
