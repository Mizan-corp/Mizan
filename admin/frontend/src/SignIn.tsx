import { type FormEvent, useState } from "react";
import { MizanLogo } from "@/components/MizanLogo";
import { api } from "@/lib/api";
import { useAuth, type User } from "@/stores/auth";
import { errorText } from "@app/lib/format";
import { Button, ErrorNote, Field, Input } from "@app/ui";

export type Session = User & { csrf_token: string };

export default function SignIn({ notice, onSignedIn }: { notice?: string; onSignedIn: (session: Session) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(notice ?? null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      // The session is an httpOnly cookie the API sets (E1-12); the answer is the user and the
      // session's CSRF token, kept in memory only. The API refuses anyone but platform staff.
      const me = await api.post<Session>("/auth/login", { username, password });
      onSignedIn(me);
    } catch (err) {
      useAuth.getState().logout();
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-svh place-items-center bg-rail px-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-2xl border border-line bg-card p-7 shadow-xl">
        <div className="mb-6">
          <div className="mb-5 flex items-center gap-2.5">
            <MizanLogo size="md" variant="icon" />
            <div className="leading-tight">
              <div className="font-bold text-ink">Mizan</div>
              <div className="text-xs text-mute">Admin panel</div>
            </div>
          </div>
          <h1 className="mt-1 text-xl font-bold tracking-[-0.02em] text-ink">Sign in to manage the platform</h1>
          <p className="mt-1 text-[13px] text-mute">For the Mizan team. Business owners sign in to their owner account instead.</p>
        </div>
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
      </form>
    </div>
  );
}
