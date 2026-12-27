import { type FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { actions, type Person, useAction, useTeam } from "@app/lib/data";
import { ago, date, errorText } from "@app/lib/format";
import { AppKey, RecoveryCodes } from "@app/SignIn";
import { useWithCode } from "@app/WithCode";
import { Badge, Button, Confirm, Empty, ErrorNote, Field, Input, LoadError, Modal, ModalActions, PageHeader, PageSkeleton, Panel, Table, Td } from "@app/ui";

function AddTeammate({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Person[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const grant = useAction(actions.grant, { success: () => "Access given. Set their staff address next: they can't sign in without one." });
  const { withCode, prompt } = useWithCode();

  useEffect(() => {
    if (q.trim().length < 2) {
      setResults(null);
      return;
    }
    const t = setTimeout(() => {
      api
        .get<{ items: Person[] }>("/admoon/team/candidates", { q: q.trim() })
        .then((r) => setResults(r.items))
        .catch((e) => setError(errorText(e)));
    }, 250);
    return () => clearTimeout(t);
  }, [q]);

  const close = () => {
    setQ("");
    setResults(null);
    setError(null);
    onClose();
  };

  return (
    <Modal
      open={open}
      onClose={close}
      wide
      title="Add a teammate"
      description="Find their Mizan account. They sign in here with the same username and password."
    >
      <Input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by username or name" />
      {error && <ErrorNote>{error}</ErrorNote>}
      <div className="mt-3 max-h-80 overflow-y-auto">
        {results === null ? (
          <p className="px-1 py-3 text-[13px] text-mute">Type at least 2 characters.</p>
        ) : results.length ? (
          <ul className="divide-y divide-line-soft">
            {results.map((p) => (
              <li key={p.id} className="flex items-center justify-between gap-3 py-2.5">
                <div className="min-w-0">
                  <div className="bidi truncate text-sm font-semibold">{p.full_name}</div>
                  <div className="truncate text-xs text-mute">
                    <span className="code">@{p.username}</span>
                    {p.workspace && <span className="bidi"> · {p.workspace}</span>}
                  </div>
                </div>
                {p.is_staff ? (
                  <Badge tone="ok">Already on the team</Badge>
                ) : (
                  <Button
                    size="sm"
                    busy={grant.isPending && grant.variables?.id === p.id}
                    onClick={() =>
                      withCode((code) => grant.mutateAsync({ id: p.id, code })).then(close, (e) => setError(errorText(e)))
                    }
                  >
                    Give access
                  </Button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="px-1 py-3 text-[13px] text-mute">No accounts match “{q}”.</p>
        )}
      </div>
      {prompt}
    </Modal>
  );
}

/** A teammate's staff address, where their emailed codes go. It takes a code from your own app (E1-12). */
function SetAddress({ person, onClose }: { person: Person | null; onClose: () => void }) {
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const save = useAction(actions.setAddress, { success: (_, r) => `Staff address set: ${r.email}` });
  const close = () => {
    setEmail("");
    setCode("");
    setError(null);
    onClose();
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    save.mutateAsync({ id: person!.id, email, code }).then(close, (err) => setError(errorText(err)));
  };
  return (
    <Modal
      open={!!person}
      onClose={close}
      title={`${person?.full_name}'s staff address`}
      description="Their sign-in codes go here until they set up an authenticator app. Use a mailbox only they read, not their owner account's address. Their next sign-in proves it."
    >
      <form onSubmit={submit} className="grid gap-4">
        <Field label="Email address">
          <Input type="email" autoFocus required value={email} onChange={(e) => setEmail(e.target.value)} placeholder={person?.email ?? ""} />
        </Field>
        <Field label="A code from your authenticator app">
          <Input autoComplete="one-time-code" required minLength={6} maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} />
        </Field>
        {error && <ErrorNote>{error}</ErrorNote>}
        <ModalActions>
          <Button onClick={close}>Cancel</Button>
          <Button type="submit" variant="primary" busy={save.isPending}>
            Set address
          </Button>
        </ModalActions>
      </form>
    </Modal>
  );
}

/** Your own authenticator app, from inside a session: a fresh emailed code first (E1-12). */
function SetUpApp({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [step, setStep] = useState<"email" | "app" | "saved">("email");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [setup, setSetup] = useState<{ secret: string; otpauth: string } | null>(null);
  const [codes, setCodes] = useState<string[]>([]);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const enable = useAction(actions.enableTwoStep, { success: () => "Authenticator app on" });
  const close = () => {
    setStep("email");
    setSentTo(null);
    setSetup(null);
    setCodes([]);
    setCode("");
    setError(null);
    onClose();
  };
  const attempt = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (step === "email")
      attempt(async () => {
        setSetup(await actions.startTwoStep(code.trim()));
        setCode("");
        setStep("app");
      });
    else
      attempt(async () => {
        setCodes((await enable.mutateAsync(code.trim())).recovery_codes);
        setStep("saved");
      });
  };
  return (
    <Modal
      open={open}
      onClose={close}
      title="Set up your authenticator app"
      description={
        step === "email"
          ? "First a code to your staff address, so a session alone can't do this."
          : step === "app"
            ? "Scan this with an authenticator app, then type the 6-digit code it shows."
            : "Save your recovery codes: each signs you in once if you lose your phone. They are not shown again."
      }
    >
      {step === "saved" ? (
        <>
          <RecoveryCodes codes={codes} />
          <ModalActions>
            <Button variant="primary" onClick={close}>
              Done
            </Button>
          </ModalActions>
        </>
      ) : (
        <form onSubmit={submit}>
          {step === "email" ? (
            <div className="mb-3 flex items-center gap-3">
              <Button size="sm" onClick={() => attempt(async () => setSentTo((await actions.emailCode("enrol")).to))}>
                {sentTo ? "Send a new code" : "Email me a code"}
              </Button>
              {sentTo && <span className="text-[13px] text-mute">Sent to {sentTo}</span>}
            </div>
          ) : (
            setup && <AppKey setup={setup} />
          )}
          <Field label={step === "email" ? "The code we emailed you" : "A code from your authenticator app"}>
            <Input autoComplete="one-time-code" autoFocus required minLength={6} maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} />
          </Field>
          {error && <ErrorNote>{error}</ErrorNote>}
          <ModalActions>
            <Button onClick={close}>Cancel</Button>
            <Button type="submit" variant="primary" busy={busy}>
              {step === "email" ? "Continue" : "Turn it on"}
            </Button>
          </ModalActions>
        </form>
      )}
    </Modal>
  );
}

/** Actions the session alone must not take ask for a current code from your own app (E1-12). */
function WithYourCode({ person, me, onClose }: { person: Person | null; me: boolean; onClose: () => void }) {
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reset = useAction(actions.resetTwoStep, { success: () => "Second step reset" });
  const renew = useAction(actions.newRecoveryCodes);
  const close = () => {
    setCode("");
    setCodes(null);
    setError(null);
    onClose();
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (me) renew.mutateAsync(code).then((r) => setCodes(r.recovery_codes), (err) => setError(errorText(err)));
    else reset.mutateAsync({ id: person!.id, code }).then(close, (err) => setError(errorText(err)));
  };
  return (
    <Modal
      open={!!person}
      onClose={close}
      title={me ? "New recovery codes" : `Reset ${person?.full_name}'s authenticator app?`}
      description={
        me
          ? "Your old recovery codes stop working."
          : "For a teammate who lost their phone and their recovery codes. They sign in with their password and a code to their staff address again, and set up a new app."
      }
    >
      {codes ? (
        <>
          <p className="mb-3 text-[13px] text-mute">Save them now: they are not shown again.</p>
          <RecoveryCodes codes={codes} />
          <ModalActions>
            <Button variant="primary" onClick={close}>
              Done
            </Button>
          </ModalActions>
        </>
      ) : (
        <form onSubmit={submit}>
          <Field label="A code from your authenticator app">
            <Input autoComplete="one-time-code" autoFocus required minLength={6} maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} />
          </Field>
          {error && <ErrorNote>{error}</ErrorNote>}
          <ModalActions>
            <Button onClick={close}>Cancel</Button>
            <Button type="submit" variant={me ? "primary" : "danger"} busy={reset.isPending || renew.isPending}>
              {me ? "Make new codes" : "Reset app"}
            </Button>
          </ModalActions>
        </form>
      )}
    </Modal>
  );
}

export default function Team() {
  const q = useTeam();
  const revoke = useAction(actions.revoke, { success: () => "Access removed" });
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Person | null>(null);
  const [withCode, setWithCode] = useState<Person | null>(null);
  const [addressing, setAddressing] = useState<Person | null>(null);
  const [settingUp, setSettingUp] = useState(false);

  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <LoadError error={q.error} retry={() => q.refetch()} />;

  return (
    <>
      <PageHeader
        title="Team"
        description="People who can sign in to this admin panel and act on every workspace. Until they set up an authenticator app, they sign in with a code sent to their staff address."
        actions={
          <Button variant="primary" onClick={() => setAdding(true)}>
            Add teammate
          </Button>
        }
      />
      <Panel flush>
        {q.data.items.length ? (
          <Table head={["Name", "Username", "Staff address", "Authenticator app", "Last action here", "Added", ""]}>
            {q.data.items.map((p) => {
              const mine = p.id === q.data.me;
              return (
                <tr key={p.id}>
                  <Td>
                    <span className="bidi font-semibold">{p.full_name}</span>
                    {mine && <Badge className="ml-2">You</Badge>}
                    <div className="text-xs text-mute">{p.workspace ?? ""}</div>
                  </Td>
                  <Td className="code text-[13px] text-ink-2">@{p.username}</Td>
                  <Td className="text-[13px]">
                    {p.email ? (
                      <>
                        <span className="code">{p.email}</span>
                        {!p.email_verified && <Badge className="ml-2">Not proven yet</Badge>}
                      </>
                    ) : (
                      <Badge tone="warn">None: can't sign in</Badge>
                    )}
                  </Td>
                  <Td>{p.two_step ? <Badge tone="ok">On</Badge> : <Badge tone="warn">Not set up</Badge>}</Td>
                  <Td className="text-ink-2">{p.last_action_at ? ago(p.last_action_at) : "No actions yet"}</Td>
                  <Td className="text-ink-2">{date(p.created_at)}</Td>
                  <Td className="text-right whitespace-nowrap">
                    {mine ? (
                      p.two_step ? (
                        <Button size="sm" variant="ghost" onClick={() => setWithCode(p)}>
                          New recovery codes
                        </Button>
                      ) : (
                        <Button size="sm" variant="ghost" onClick={() => setSettingUp(true)}>
                          Set up your app
                        </Button>
                      )
                    ) : (
                      <>
                        <Button size="sm" variant="ghost" onClick={() => setAddressing(p)}>
                          {p.email ? "Change address" : "Set address"}
                        </Button>
                        {p.two_step && (
                          <Button size="sm" variant="ghost" onClick={() => setWithCode(p)}>
                            Reset app
                          </Button>
                        )}
                        <Button size="sm" variant="ghost" onClick={() => setRemoving(p)}>
                          Remove access
                        </Button>
                      </>
                    )}
                  </Td>
                </tr>
              );
            })}
          </Table>
        ) : (
          <Empty title="No teammates." />
        )}
      </Panel>

      <AddTeammate open={adding} onClose={() => setAdding(false)} />
      <SetAddress person={addressing} onClose={() => setAddressing(null)} />
      <SetUpApp open={settingUp} onClose={() => setSettingUp(false)} />
      <WithYourCode person={withCode} me={withCode?.id === q.data.me} onClose={() => setWithCode(null)} />
      <Confirm
        open={!!removing}
        onClose={() => setRemoving(null)}
        title={`Remove ${removing?.full_name}'s access?`}
        body="They can no longer sign in to the admin panel. Their account in their own workspace stays as it is."
        confirmLabel="Remove access"
        danger
        onConfirm={() => revoke.mutateAsync(removing!.id)}
      />
    </>
  );
}
