import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import QRCode from "qrcode";
import { MizanLogo } from "@/components/MizanLogo";
import { ApiError, api } from "@/lib/api";
import { useAuth, type User } from "@/stores/auth";
import { errorText } from "@app/lib/format";
import { Button, ErrorNote, Field, Input } from "@app/ui";
import { toast } from "sonner";

export type Session = User & { csrf_token: string };
type Answer = Session & { recovery_codes?: string[]; recovery_codes_left?: number };
type Stage =
  | { kind: "password" }
  | { kind: "code" }
  | { kind: "setup"; secret: string; otpauth: string }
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
  const [qr, setQr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(notice ?? null);

  useEffect(() => {
    if (stage.kind === "setup") QRCode.toDataURL(stage.otpauth, { margin: 1, width: 200 }).then(setQr, () => setQr(null));
  }, [stage]);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      useAuth.getState().logout();
      // The ten minutes after the password ran out, or the challenge was used: start again.
      if (err instanceof ApiError && err.status === 401) setStage({ kind: "password" });
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  // The password first. The API answers with a short-lived httpOnly challenge cookie and the second
  // step to show; the session cookie comes only after the code (E1-12).
  const submitPassword = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const next = await api.post<{ step: "code" } | { step: "setup"; secret: string; otpauth: string }>("/auth/login", { username, password });
      setPassword("");
      setCode("");
      setStage(next.step === "setup" ? { kind: "setup", secret: next.secret, otpauth: next.otpauth } : { kind: "code" });
    });
  };

  const submitCode = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const { recovery_codes, recovery_codes_left, ...session } = await api.post<Answer>("/auth/login/code", { code });
      if (recovery_codes) return setStage({ kind: "saved", codes: recovery_codes, session });
      if (recovery_codes_left !== undefined)
        toast.warning(`You used a recovery code. ${recovery_codes_left} left: make new ones on the Team page.`, { duration: 12000 });
      onSignedIn(session);
    });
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
        onSubmit={submitCode}
        title="Set up your second step"
        lead="Scan this with an authenticator app (Google Authenticator, 1Password, Authy…), then type the 6-digit code it shows."
      >
        <div className="mb-4 grid place-items-center gap-2">
          {qr ? <img src={qr} alt="QR code for your authenticator app" width={200} height={200} className="rounded-lg border border-line" /> : <div className="size-[200px]" />}
          <div className="text-center text-xs text-mute">
            Or enter this key:
            <div className="code mt-0.5 select-all text-ink-2">{stage.secret.match(/.{1,4}/g)?.join(" ")}</div>
          </div>
        </div>
        {codeField()}
        {error && <ErrorNote>{error}</ErrorNote>}
        <Button type="submit" variant="primary" busy={busy} className="mt-6 w-full">
          Turn on and sign in
        </Button>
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
