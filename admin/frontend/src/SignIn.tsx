import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import QRCode from "qrcode";
import { MizanLogo } from "@/components/MizanLogo";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { errorText } from "@app/lib/format";
import { Button, ErrorNote, Field, Input } from "@app/ui";
import { toast } from "sonner";

/** What the API says about whoever is signed in: platform staff, who are no workspace's user (ADR-022). */
export interface Session {
  id: string;
  username: string;
  full_name: string;
  csrf_token: string;
  two_step: boolean;
  recovery_codes_left?: number | null;
}

/** The shared store holds an ERP user's shape: the name shown, and the CSRF token its writes carry. */
export const keepSession = (s: Session) =>
  useAuth.getState().setSession(
    { id: s.id, username: s.username, full_name: s.full_name, role: "admin", permissions: [], is_manager: false, default_warehouse_id: null },
    s.csrf_token,
  );

type Setup = { secret: string; otpauth: string };

/** Ten one-time recovery codes, shown once (the Account page). */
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
  const [stage, setStage] = useState<"password" | "code">("password");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(notice ?? null);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      useAuth.getState().logout();
      // The ten minutes after the password ran out, or the challenge was used: start again.
      if (err instanceof ApiError && err.status === 401) setStage("password");
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  // The password signs in. With two-step sign-in on, the API answers with a short-lived httpOnly
  // challenge cookie instead, and the session comes only after the app's code (E1-12).
  const submitPassword = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const answer = await api.post<Session | { step: "code" }>("/auth/login", { username, password });
      setPassword("");
      setCode("");
      if ("step" in answer) setStage("code");
      else onSignedIn(answer);
    });
  };

  const submitCode = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const session = await api.post<Session>("/auth/login/code", { code });
      if (typeof session.recovery_codes_left === "number")
        toast.warning(`You used a recovery code. ${session.recovery_codes_left} left: make new ones on your account page.`, { duration: 12000 });
      onSignedIn(session);
    });
  };

  if (stage === "code")
    return (
      <Card onSubmit={submitCode} title="Enter your code" lead="The 6-digit code from your authenticator app.">
        <Field label="Code" hint="Lost your phone? Type one of your recovery codes instead.">
          <Input autoComplete="one-time-code" autoFocus required minLength={6} maxLength={24} spellCheck={false} value={code} onChange={(e) => setCode(e.target.value)} />
        </Field>
        {error && <ErrorNote>{error}</ErrorNote>}
        <Button type="submit" variant="primary" busy={busy} className="mt-6 w-full">
          Sign in
        </Button>
        <button type="button" className="mt-3 w-full text-center text-[13px] text-mute hover:text-ink" onClick={() => setStage("password")}>
          Start over
        </button>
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
        Sign in
      </Button>
    </Card>
  );
}
