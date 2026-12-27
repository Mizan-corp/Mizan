import { type FormEvent, useState } from "react";
import { actions, type Handover, type Person, useAction, useTeam } from "@app/lib/data";
import { ago, date, errorText } from "@app/lib/format";
import { useConfirmed } from "@app/Confirmed";
import { Badge, Button, Confirm, Empty, ErrorNote, Field, Input, LoadError, Modal, ModalActions, PageHeader, PageSkeleton, Panel, Table, Td } from "@app/ui";

/** A temporary password, shown once: the teammate changes it on their account page. */
function TemporaryPassword({ given, onClose }: { given: Handover; onClose: () => void }) {
  return (
    <Modal open onClose={onClose} title={`A temporary password for @${given.username}`} description="Give it to them yourself. It isn't shown again; they change it on their account page.">
      <code className="code block select-all rounded-lg border border-line bg-paper px-4 py-3 text-sm">{given.password}</code>
      <ModalActions>
        <Button variant="primary" onClick={onClose}>
          Done
        </Button>
      </ModalActions>
    </Modal>
  );
}

/** A teammate gets an account for this panel, tied to no workspace (ADR-022). */
function AddTeammate({ onClose, onAdded }: { onClose: () => void; onAdded: (given: Handover) => void }) {
  const [fullName, setFullName] = useState("");
  const [username, setUsername] = useState("");
  const [error, setError] = useState<string | null>(null);
  const add = useAction(actions.addTeammate, { success: () => "Teammate added" });
  const { confirmed, prompt } = useConfirmed();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    confirmed((proof) => add.mutateAsync({ username, full_name: fullName, ...proof })).then(onAdded, (err) => setError(errorText(err)));
  };
  return (
    <>
      <Modal open onClose={onClose} title="Add a teammate" description="They get an account for this panel only, separate from any owner account or workspace login they have.">
        <form onSubmit={submit} className="grid gap-4">
          <Field label="Name">
            <Input autoFocus required minLength={2} maxLength={128} value={fullName} onChange={(e) => setFullName(e.target.value)} />
          </Field>
          <Field label="Username" hint="Letters, digits, dots, dashes and underscores.">
            <Input className="code" required minLength={3} maxLength={64} autoCapitalize="none" spellCheck={false} value={username} onChange={(e) => setUsername(e.target.value)} />
          </Field>
          {error && <ErrorNote>{error}</ErrorNote>}
          <ModalActions>
            <Button onClick={onClose}>Cancel</Button>
            <Button type="submit" variant="primary" busy={add.isPending}>
              Add teammate
            </Button>
          </ModalActions>
        </form>
      </Modal>
      {prompt}
    </>
  );
}

export default function Team() {
  const q = useTeam();
  const revoke = useAction(actions.revoke, { success: () => "Access removed" });
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Person | null>(null);
  const [resetting, setResetting] = useState<Person | null>(null);
  const [forgot, setForgot] = useState<Person | null>(null);
  const [given, setGiven] = useState<Handover | null>(null);
  const newPassword = useAction(actions.resetTeammatePassword);
  const reset = useAction(actions.resetTwoStep, { success: () => "Their two-step sign-in is off" });
  const { confirmed, prompt } = useConfirmed();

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
          <Table head={["Name", "Username", "Two-step sign-in", "Last action here", "Added", ""]}>
            {q.data.items.map((p) => {
              const mine = p.id === q.data.me;
              return (
                <tr key={p.id}>
                  <Td>
                    <span className="bidi font-semibold">{p.full_name}</span>
                    {mine && <Badge className="ml-2">You</Badge>}
                  </Td>
                  <Td className="code text-[13px] text-ink-2">@{p.username}</Td>
                  <Td>{p.two_step ? <Badge tone="ok">On</Badge> : <Badge>Off</Badge>}</Td>
                  <Td className="text-ink-2">{p.last_action_at ? ago(p.last_action_at) : "No actions yet"}</Td>
                  <Td className="text-ink-2">{date(p.created_at)}</Td>
                  <Td className="text-right whitespace-nowrap">
                    {!mine && (
                      <>
                        {p.two_step && (
                          <Button size="sm" variant="ghost" onClick={() => setResetting(p)}>
                            Turn off two-step
                          </Button>
                        )}
                        <Button size="sm" variant="ghost" onClick={() => setForgot(p)}>
                          New password
                        </Button>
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

      {adding && (
        <AddTeammate
          onClose={() => setAdding(false)}
          onAdded={(g) => {
            setAdding(false);
            setGiven(g);
          }}
        />
      )}
      {given && <TemporaryPassword given={given} onClose={() => setGiven(null)} />}
      <Confirm
        open={!!forgot}
        onClose={() => setForgot(null)}
        title={`Give ${forgot?.full_name} a new password?`}
        body="Their password stops working and they are signed out everywhere. You get a temporary one to give them."
        confirmLabel="Make a temporary password"
        danger
        onConfirm={() => confirmed((proof) => newPassword.mutateAsync({ id: forgot!.id, ...proof })).then(setGiven)}
      />
      <Confirm
        open={!!resetting}
        onClose={() => setResetting(null)}
        title={`Turn off ${resetting?.full_name}'s two-step sign-in?`}
        body="For a teammate who lost their phone and their recovery codes. They sign in with their password, and can turn it on again."
        confirmLabel="Turn off"
        danger
        onConfirm={() => confirmed((proof) => reset.mutateAsync({ id: resetting!.id, ...proof }))}
      />
      {prompt}
      <Confirm
        open={!!removing}
        onClose={() => setRemoving(null)}
        title={`Remove ${removing?.full_name}'s access?`}
        body="They can no longer sign in to the admin panel. An owner account or a workspace login they have stays as it is."
        confirmLabel="Remove access"
        danger
        onConfirm={() => revoke.mutateAsync(removing!.id)}
      />
    </>
  );
}
