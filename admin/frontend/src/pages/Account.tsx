import { type FormEvent, type ReactNode, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/stores/auth";
import { AppKey, RecoveryCodes, type Session } from "@app/SignIn";
import { useConfirmed } from "@app/Confirmed";
import { actions, useAction, useMe } from "@app/lib/data";
import { errorText } from "@app/lib/format";
import { Badge, Button, ErrorNote, Field, Input, LoadError, Modal, ModalActions, PageHeader, PageSkeleton, Panel } from "@app/ui";

const MIN_PASSWORD = 10;

function PasswordInput({ label, hint, value, onChange, fresh, first }: { label: string; hint?: string; value: string; onChange: (v: string) => void; fresh?: boolean; first?: boolean }) {
  return (
    <Field label={label} hint={hint}>
      <Input
        type="password"
        autoComplete={fresh ? "new-password" : "current-password"}
        autoFocus={first}
        required
        minLength={fresh ? MIN_PASSWORD : undefined}
        maxLength={128}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </Field>
  );
}

function CodeInput({ label, value, onChange, recovery, first }: { label: string; value: string; onChange: (v: string) => void; recovery?: boolean; first?: boolean }) {
  return (
    <Field label={label}>
      <Input autoComplete="one-time-code" autoFocus={first} required minLength={6} maxLength={recovery ? 24 : 6} spellCheck={false} value={value} onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

/** A dialog's own state goes when it closes: it is unmounted, not hidden. */
type Dialog = { onClose: () => void };

function ChangePassword({ onClose }: Dialog) {
  const queryClient = useQueryClient();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState<string | null>(null);
  const change = useAction(actions.changePassword, { success: () => "Password changed. You're signed out everywhere else." });
  const { confirmed, prompt } = useConfirmed();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (next !== again) return setError("The two new passwords are different.");
    confirmed(({ code }) => change.mutateAsync({ current, new: next, code })).then(
      (session) => {
        useAuth.getState().setSession(session, session.csrf_token); // a new session, with its own CSRF token
        queryClient.setQueryData<Session>(["me"], session);
        onClose();
      },
      (err) => setError(errorText(err)),
    );
  };
  return (
    <>
      <Modal open onClose={onClose} title="Change your password" description="Your login in your workspace uses this password too. You'll be signed out everywhere else.">
        <form onSubmit={submit} className="grid gap-4">
          <PasswordInput label="Current password" value={current} onChange={setCurrent} first />
          <PasswordInput label="New password" hint={`At least ${MIN_PASSWORD} characters.`} value={next} onChange={setNext} fresh />
          <PasswordInput label="New password again" value={again} onChange={setAgain} fresh />
          {error && <ErrorNote>{error}</ErrorNote>}
          <ModalActions>
            <Button onClick={onClose}>Cancel</Button>
            <Button type="submit" variant="primary" busy={change.isPending}>
              Change password
            </Button>
          </ModalActions>
        </form>
      </Modal>
      {prompt}
    </>
  );
}

/** The password, then the app's key and the recovery codes, then the app's first code: only that turns it on. */
function TurnOn({ onClose }: Dialog) {
  const [password, setPassword] = useState("");
  const [setup, setSetup] = useState<{ secret: string; otpauth: string; recovery_codes: string[] } | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const start = useAction(actions.startTwoStep);
  const enable = useAction(actions.enableTwoStep, { success: () => "Two-step sign-in is on" });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (setup) enable.mutateAsync(code.trim()).then(onClose, (err) => setError(errorText(err)));
    else start.mutateAsync(password).then(setSetup, (err) => setError(errorText(err)));
  };
  return (
    <Modal
      open
      onClose={onClose}
      title="Turn on two-step sign-in"
      description={setup ? "It stays off until you type a code from the app." : "Signing in will take your password and a code from an authenticator app on your phone."}
    >
      <form onSubmit={submit} className="grid gap-4">
        {setup ? (
          <>
            <div>
              <h3 className="mb-2 text-sm font-semibold">1. Scan this with an authenticator app</h3>
              <AppKey setup={setup} />
            </div>
            <div>
              <h3 className="text-sm font-semibold">2. Save your recovery codes</h3>
              <p className="mb-2 mt-1 text-[13px] text-mute">Each one signs you in once if you lose your phone. They aren't shown again.</p>
              <RecoveryCodes codes={setup.recovery_codes} />
            </div>
            <CodeInput label="3. The 6-digit code the app shows now" value={code} onChange={setCode} />
          </>
        ) : (
          <PasswordInput label="Your password" value={password} onChange={setPassword} first />
        )}
        {error && <ErrorNote>{error}</ErrorNote>}
        <ModalActions>
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" busy={start.isPending || enable.isPending}>
            {setup ? "Turn on" : "Continue"}
          </Button>
        </ModalActions>
      </form>
    </Modal>
  );
}

function TurnOff({ onClose }: Dialog) {
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const disable = useAction(actions.disableTwoStep, { success: () => "Two-step sign-in is off" });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    disable.mutateAsync({ password, code: code.trim() }).then(onClose, (err) => setError(errorText(err)));
  };
  return (
    <Modal open onClose={onClose} title="Turn off two-step sign-in" description="You'll sign in with your password only. The app's key and your recovery codes stop working.">
      <form onSubmit={submit} className="grid gap-4">
        <PasswordInput label="Your password" value={password} onChange={setPassword} first />
        <CodeInput label="A code from your authenticator app, or a recovery code" value={code} onChange={setCode} recovery />
        {error && <ErrorNote>{error}</ErrorNote>}
        <ModalActions>
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" busy={disable.isPending}>
            Turn off
          </Button>
        </ModalActions>
      </form>
    </Modal>
  );
}

function NewRecoveryCodes({ onClose }: Dialog) {
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const renew = useAction(actions.newRecoveryCodes);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    renew.mutateAsync(code.trim()).then((r) => setCodes(r.recovery_codes), (err) => setError(errorText(err)));
  };
  return (
    <Modal open onClose={onClose} title="New recovery codes" description={codes ? "Save them now: they aren't shown again." : "Your old recovery codes stop working."}>
      {codes ? (
        <>
          <RecoveryCodes codes={codes} />
          <ModalActions>
            <Button variant="primary" onClick={onClose}>
              Done
            </Button>
          </ModalActions>
        </>
      ) : (
        <form onSubmit={submit} className="grid gap-4">
          <CodeInput label="A code from your authenticator app" value={code} onChange={setCode} first />
          {error && <ErrorNote>{error}</ErrorNote>}
          <ModalActions>
            <Button onClick={onClose}>Cancel</Button>
            <Button type="submit" variant="primary" busy={renew.isPending}>
              Make new codes
            </Button>
          </ModalActions>
        </form>
      )}
    </Modal>
  );
}

function Setting({ title, state, children, actions: buttons }: { title: string; state?: ReactNode; children: ReactNode; actions: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-b border-line-soft px-5 py-4 last:border-b-0">
      <div className="min-w-0 flex-1 basis-72">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          {title}
          {state}
        </h2>
        <p className="mt-1 text-[13px] text-mute">{children}</p>
      </div>
      <div className="flex flex-wrap gap-2">{buttons}</div>
    </div>
  );
}

export default function Account() {
  const me = useMe();
  const [open, setOpen] = useState<"password" | "on" | "off" | "codes" | null>(null);
  const close = () => setOpen(null);

  if (me.isPending) return <PageSkeleton />;
  if (me.isError) return <LoadError error={me.error} retry={() => me.refetch()} />;
  const on = me.data.two_step;

  return (
    <>
      <PageHeader title="Your account" description={`Signed in as @${me.data.username}`} />
      <Panel flush>
        <Setting title="Password" actions={<Button onClick={() => setOpen("password")}>Change password</Button>}>
          Changing it signs you out everywhere else.
        </Setting>
        <Setting
          title="Two-step sign-in"
          state={<Badge tone={on ? "ok" : "mute"}>{on ? "On" : "Off"}</Badge>}
          actions={
            on ? (
              <>
                <Button onClick={() => setOpen("codes")}>New recovery codes</Button>
                <Button onClick={() => setOpen("off")}>Turn off</Button>
              </>
            ) : (
              <Button onClick={() => setOpen("on")}>Turn on</Button>
            )
          }
        >
          {on
            ? `You sign in with your password and a code from your authenticator app. Recovery codes left: ${me.data.recovery_codes_left ?? 0}.`
            : "You sign in with your password. Turn this on to also ask for a code from an authenticator app."}
        </Setting>
      </Panel>
      {open === "password" && <ChangePassword onClose={close} />}
      {open === "on" && <TurnOn onClose={close} />}
      {open === "off" && <TurnOff onClose={close} />}
      {open === "codes" && <NewRecoveryCodes onClose={close} />}
    </>
  );
}
