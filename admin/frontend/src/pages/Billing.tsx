import { type FormEvent, useId, useState } from "react";
import { Download } from "lucide-react";
import { toast } from "sonner";
import { downloadExport } from "@/lib/api";
import { actions, type Invoice, useAction, useBilling } from "@app/lib/data";
import { date, errorText, exactMoney, methodLabel, money, num, planLabel, plural } from "@app/lib/format";
import { useConfirmed } from "@app/Confirmed";
import { COMPLIMENTARY } from "@/lib/planTime";
import {
  Badge,
  Button,
  Empty,
  ErrorNote,
  Field,
  Figures,
  Input,
  LoadError,
  Modal,
  ModalActions,
  PageHeader,
  PageSkeleton,
  Panel,
  Segmented,
  Table,
  Td,
  Textarea,
  WorkspaceLink,
} from "@app/ui";

export function InvoiceStatus({ status, free }: { status: string; free?: boolean }) {
  if (free && status === "paid") return <Badge tone="info">Complimentary</Badge>;
  const map: Record<string, ["ok" | "warn" | "bad" | "mute", string]> = {
    paid: ["ok", "Paid"],
    pending: ["warn", "Unpaid"],
    failed: ["bad", "Failed"],
    refunded: ["mute", "Refunded"],
    cancelled: ["mute", "Abandoned checkout"],
    void: ["mute", "Void"],
  };
  const [tone, label] = map[status] ?? ["mute", status];
  return <Badge tone={tone}>{label}</Badge>;
}

export function MarkPaidDialog({
  open,
  onClose,
  invoiceRef,
  amount,
}: {
  open: boolean;
  onClose: () => void;
  invoiceRef: string;
  amount: number;
}) {
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const mark = useAction(actions.markPaid, { success: (v) => `${v.ref} marked paid` });
  const close = () => {
    setReference("");
    setNote("");
    setError(null);
    onClose();
  };
  return (
    <Modal
      open={open}
      onClose={close}
      title={`Mark ${invoiceRef} paid`}
      description={
        <>
          Only after you've seen <span className="data font-semibold text-ink">{money(amount)}</span> arrive. The workspace moves to
          this plan immediately and its trial ends.
        </>
      }
    >
      <div className="grid gap-4">
        <Field label="Transfer reference" hint="From the bank, InstaPay or Vodafone Cash receipt.">
          <Input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="e.g. FT26113045" />
        </Field>
        <Field label="Note (optional)">
          <Textarea value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
      <ModalActions>
        <Button variant="ghost" onClick={close}>
          Cancel
        </Button>
        <Button
          variant="primary"
          busy={mark.isPending}
          onClick={() =>
            mark
              .mutateAsync({ ref: invoiceRef, reference: reference.trim() || undefined, note: note.trim() || undefined })
              .then(close, (e) => setError(errorText(e)))
          }
        >
          Mark paid
        </Button>
      </ModalActions>
    </Modal>
  );
}

/** The receipt the owner downloads for a paid invoice (#69). */
function ReceiptButton({ invoiceRef }: { invoiceRef: string }) {
  const [busy, setBusy] = useState(false);
  async function download() {
    setBusy(true);
    try {
      await downloadExport(`/admoon/billing/invoices/${encodeURIComponent(invoiceRef)}/receipt.pdf`, undefined, `Mizan-receipt-${invoiceRef}.pdf`);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Button size="sm" onClick={download} busy={busy} aria-label={`Download receipt ${invoiceRef}`}>
      {!busy && <Download />} Receipt
    </Button>
  );
}

/** Ask Paymob about a pending invoice whose callback never came (#67). */
function CheckPaymobButton({ invoiceRef }: { invoiceRef: string }) {
  const check = useAction(actions.checkPaymob, {
    success: (_, r) => (r.status === "paid" ? `${invoiceRef} is paid: activated` : `Paymob has no payment for ${invoiceRef} yet`),
  });
  return (
    <Button size="sm" busy={check.isPending} onClick={() => check.mutateAsync(invoiceRef).catch((e) => toast.error(errorText(e)))}>
      Check with Paymob
    </Button>
  );
}

const free = (i: Invoice) => i.method === COMPLIMENTARY;

/** What an invoice is for: "Pro · 6 months", "Pro · complimentary", "Setup by our team". */
export function paidFor(i: Pick<Invoice, "plan" | "cycle" | "months" | "method">): string {
  if (i.months === 0) return "Setup by our team";
  const length = i.method === COMPLIMENTARY ? "complimentary"
    : !i.months ? (i.cycle === "annual" ? "yearly" : "monthly")
      : i.months % 12 ? plural(i.months, "month") : plural(i.months / 12, "year");
  return `${planLabel(i.plan)} · ${length}`;
}

/** What voiding an invoice does to its workspace, before it is done. */
export function voidEffect(i: Pick<Invoice, "months" | "back_to">, now = Date.now()): string {
  if (i.months === 0 || !i.back_to) return "The plan and its dates stay as they are.";
  const { plan, until } = i.back_to;
  const to = plan === "trial" ? "its trial" : planLabel(plan);
  if (!until) return `The workspace goes back to ${to}, with no end date.`;
  return new Date(until).getTime() > now
    ? `The workspace goes back to ${to}, until ${date(until)}.`
    : `The workspace goes back to ${to}, which ended on ${date(until)}: it becomes read-only.`;
}

/** Undo a payment recorded by mistake, or a free period: the invoice stays in the list, void. */
function VoidDialog({ invoice: i, onClose }: { invoice: Invoice; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const undo = useAction(actions.voidPayment, { success: (v) => `${v.ref} is void` });
  const { confirmed, prompt } = useConfirmed();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    confirmed((proof) => undo.mutateAsync({ ref: i.ref, reason: reason.trim(), ...proof }), `You're voiding ${i.ref}.`).then(onClose, (err) => setError(errorText(err)));
  };
  return (
    <>
      <Modal open onClose={onClose} title={`Void ${i.ref}?`}>
        <form onSubmit={submit}>
          <div className="grid gap-2 text-sm text-ink-2">
            <p>{free(i) ? `${paidFor(i)}, until ${date(i.period_end)}.` : `${exactMoney(i.amount_egp)} by ${methodLabel(i.method)}, received ${date(i.paid_at)}.`}</p>
            <p>{voidEffect(i)} The invoice stays in the list as void.</p>
            {!free(i) && <p>No money is returned by this: send it back yourself if it's owed.</p>}
          </div>
          <div className="mt-4">
            <Field label="Reason" hint="Saved in the activity log. The owner sees only that it was voided.">
              <Textarea required minLength={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
          </div>
          {error && <ErrorNote>{error}</ErrorNote>}
          <ModalActions>
            <Button variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" variant="danger" busy={undo.isPending} disabled={reason.trim().length < 3}>
              {free(i) ? "Void the free period" : "Void the payment"}
            </Button>
          </ModalActions>
        </form>
      </Modal>
      {prompt}
    </>
  );
}

function InvoiceRow({ i, showWorkspace, onPay, onVoid }: { i: Invoice; showWorkspace?: boolean; onPay: () => void; onVoid: () => void }) {
  const why = useId();
  const setup = i.months === 0 ? undefined : i.items.find((x) => x.key === "setup");
  return (
    <tr className="hover:bg-paper/60">
      <Td>
        <div className="code text-[13px] whitespace-nowrap">{i.ref}</div>
        <div className="mt-0.5 text-xs text-mute">{date(i.created_at)}</div>
      </Td>
      {showWorkspace && (
        <Td>
          <WorkspaceLink id={i.tenant_id ?? null} name={i.tenant_name ?? "Deleted workspace"} />
        </Td>
      )}
      <Td className="min-w-56">
        <div>{paidFor(i)}</div>
        {i.months !== 0 && i.period_end && (
          <div className="mt-0.5 text-xs text-mute">
            {date(i.period_start)} to {date(i.period_end)}
          </div>
        )}
        {setup && (
          <div className="mt-0.5 text-xs text-mute">
            Setup {setup.amount_egp ? exactMoney(setup.amount_egp) : <>free: <span className="bidi">{setup.reason}</span></>}
          </div>
        )}
        {i.notes && <div className="bidi mt-0.5 text-xs whitespace-pre-line text-mute">{i.notes}</div>}
      </Td>
      <Td className="data whitespace-nowrap">{free(i) ? <span className="text-mute">Free</span> : <span className={i.status === "void" ? "text-mute line-through" : undefined}>{exactMoney(i.amount_egp)}</span>}</Td>
      <Td className="text-ink-2">
        {free(i) ? "—" : methodLabel(i.method)}
        {i.reference && !i.paymob && !free(i) && <div className="code mt-0.5 text-xs text-mute">{i.reference}</div>}
      </Td>
      <Td>
        <InvoiceStatus status={i.status} free={free(i)} />
        {i.status === "void" ? (
          <div className="mt-0.5 text-xs text-mute">
            {date(i.voided_at)} · <span className="bidi">{i.void_reason}</span>
          </div>
        ) : (
          i.paid_at && !free(i) && <div className="mt-0.5 text-xs text-mute">{date(i.paid_at)}</div>
        )}
      </Td>
      <Td>
        <div className="flex justify-end gap-2">
          {i.status === "pending" && i.paymob && <CheckPaymobButton invoiceRef={i.ref} />}
          {i.status === "pending" && (
            <Button size="sm" onClick={onPay}>
              Mark paid
            </Button>
          )}
          {i.status === "paid" && !free(i) && <ReceiptButton invoiceRef={i.ref} />}
          {i.status === "paid" && (
            <Button size="sm" onClick={onVoid} disabled={!!i.cant_void} aria-label={`Void ${i.ref}`} aria-describedby={i.cant_void ? why : undefined}>
              Void
            </Button>
          )}
        </div>
        {i.cant_void && (
          <p id={why} className="mt-1 ml-auto max-w-52 text-right text-xs text-mute">
            {i.cant_void}
          </p>
        )}
      </Td>
    </tr>
  );
}

export function InvoiceTable({ invoices, showWorkspace }: { invoices: Invoice[]; showWorkspace?: boolean }) {
  const [paying, setPaying] = useState<Invoice | null>(null);
  const [voiding, setVoiding] = useState<Invoice | null>(null);
  if (!invoices.length) return <Empty title="No invoices yet.">An invoice appears here when a payment is recorded, or an owner starts a checkout.</Empty>;
  return (
    <>
      <Table head={["Invoice", ...(showWorkspace ? ["Workspace"] : []), "Paid for", "Amount", "Method", "Status", ""]}>
        {invoices.map((i) => (
          <InvoiceRow key={i.ref} i={i} showWorkspace={showWorkspace} onPay={() => setPaying(i)} onVoid={() => setVoiding(i)} />
        ))}
      </Table>
      {paying && <MarkPaidDialog open onClose={() => setPaying(null)} invoiceRef={paying.ref} amount={paying.amount_egp} />}
      {voiding && <VoidDialog invoice={voiding} onClose={() => setVoiding(null)} />}
    </>
  );
}

export default function Billing() {
  const [status, setStatus] = useState<"all" | "pending" | "paid" | "failed">("all");
  const q = useBilling(status === "all" ? undefined : status);

  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <LoadError error={q.error} retry={() => q.refetch()} />;
  const { summary, invoices } = q.data;

  return (
    <>
      <PageHeader title="Billing" description="Payments our team recorded, free periods, and invoices from owners' checkouts. Record a payment from the workspace's page." />
      <Figures
        items={[
          { label: "Monthly revenue", value: money(summary.mrr_egp), hint: "From paid invoices; yearly plans ÷ 12" },
          { label: "Paying workspaces", value: num(summary.paying), hint: summary.complimentary ? `+${summary.complimentary} on a paid plan for free` : undefined },
          { label: "Waiting for payment", value: money(summary.pending_egp), hint: `${num(summary.pending_count)} unpaid invoices` },
          { label: "Collected this month", value: money(summary.collected_this_month_egp) },
        ]}
      />

      <div className="mt-7">
        <Panel
          flush
          title={
            <Segmented
              value={status}
              onChange={setStatus}
              items={[
                { value: "all", label: "All" },
                { value: "pending", label: "Unpaid" },
                { value: "paid", label: "Paid" },
                { value: "failed", label: "Failed" },
              ]}
            />
          }
        >
          <InvoiceTable invoices={invoices} showWorkspace />
        </Panel>
      </div>
    </>
  );
}
