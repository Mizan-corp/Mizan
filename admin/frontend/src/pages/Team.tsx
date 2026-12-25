import { type FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { actions, type Person, useAction, useTeam } from "@app/lib/data";
import { ago, date, errorText } from "@app/lib/format";
import { RecoveryCodes } from "@app/SignIn";
import { Badge, Button, Confirm, Empty, ErrorNote, Field, Input, LoadError, Modal, ModalActions, PageHeader, PageSkeleton, Panel, Table, Td } from "@app/ui";

function AddTeammate({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Person[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const grant = useAction(actions.grant, { success: () => "Access given" });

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
                    busy={grant.isPending && grant.variables === p.id}
                    onClick={() =>
                      grant.mutateAsync(p.id).then(close, (e) => setError(errorText(e)))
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
      title={me ? "New recovery codes" : `Reset ${person?.full_name}'s second step?`}
      description={
        me
          ? "Your old recovery codes stop working."
          : "For a teammate who lost their phone and their recovery codes. Their next sign-in, with their password, sets it up again."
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
              {me ? "Make new codes" : "Reset second step"}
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

  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <LoadError error={q.error} retry={() => q.refetch()} />;

  return (
    <>
      <PageHeader
        title="Team"
        description="People who can sign in to this admin panel and act on every workspace."
        actions={
          <Button variant="primary" onClick={() => setAdding(true)}>
            Add teammate
          </Button>
        }
      />
      <Panel flush>
        {q.data.items.length ? (
          <Table head={["Name", "Username", "Home workspace", "Second step", "Last action here", "Added", ""]}>
            {q.data.items.map((p) => (
              <tr key={p.id}>
                <Td>
                  <span className="bidi font-semibold">{p.full_name}</span>
                  {p.id === q.data.me && <Badge className="ml-2">You</Badge>}
                </Td>
                <Td className="code text-[13px] text-ink-2">@{p.username}</Td>
                <Td className="bidi text-ink-2">{p.workspace ?? "—"}</Td>
                <Td>{p.two_step ? <Badge tone="ok">On</Badge> : <Badge tone="warn">Not set up</Badge>}</Td>
                <Td className="text-ink-2">{p.last_action_at ? ago(p.last_action_at) : "No actions yet"}</Td>
                <Td className="text-ink-2">{date(p.created_at)}</Td>
                <Td className="text-right whitespace-nowrap">
                  {p.id === q.data.me ? (
                    <Button size="sm" variant="ghost" onClick={() => setWithCode(p)}>
                      New recovery codes
                    </Button>
                  ) : (
                    <>
                      {p.two_step && (
                        <Button size="sm" variant="ghost" onClick={() => setWithCode(p)}>
                          Reset second step
                        </Button>
                      )}
                      <Button size="sm" variant="ghost" onClick={() => setRemoving(p)}>
                        Remove access
                      </Button>
                    </>
                  )}
                </Td>
              </tr>
            ))}
          </Table>
        ) : (
          <Empty title="No teammates." />
        )}
      </Panel>

      <AddTeammate open={adding} onClose={() => setAdding(false)} />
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
