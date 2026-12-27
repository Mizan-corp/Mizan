import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { actions, type Person, useAction, useTeam } from "@app/lib/data";
import { ago, date, errorText } from "@app/lib/format";
import { useConfirmed } from "@app/Confirmed";
import { Badge, Button, Confirm, Empty, ErrorNote, Input, LoadError, Modal, PageHeader, PageSkeleton, Panel, Table, Td } from "@app/ui";

function AddTeammate({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Person[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const grant = useAction(actions.grant, { success: () => "Access given" });
  const { confirmed, prompt } = useConfirmed();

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
                      confirmed((proof) => grant.mutateAsync({ id: p.id, ...proof })).then(close, (e) => setError(errorText(e)))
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

export default function Team() {
  const q = useTeam();
  const revoke = useAction(actions.revoke, { success: () => "Access removed" });
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Person | null>(null);
  const [resetting, setResetting] = useState<Person | null>(null);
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
                    <div className="text-xs text-mute">{p.workspace ?? ""}</div>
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
        body="They can no longer sign in to the admin panel. Their account in their own workspace stays as it is."
        confirmLabel="Remove access"
        danger
        onConfirm={() => revoke.mutateAsync(removing!.id)}
      />
    </>
  );
}
