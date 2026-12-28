import { useState } from "react";
import { Link } from "react-router-dom";
import { Download } from "lucide-react";
import { toast } from "sonner";
import { downloadExport } from "@/lib/api";
import { type Invoice, useInvoices } from "@app/lib/data";
import { COMPLIMENTARY } from "@/lib/planTime";
import { SETUP } from "@/lib/plans";
import { date, errorText, INVOICE_STATUS, METHOD_LABEL, money, monthsText, planLabel } from "@app/lib/format";
import { Badge, Button, Empty, LoadError, PageHeader, PageSkeleton, Panel, Money } from "@app/ui";

/** A paid invoice's PDF receipt (#69). */
export function ReceiptButton({ invoiceRef }: { invoiceRef: string }) {
  const [busy, setBusy] = useState(false);
  async function download() {
    setBusy(true);
    try {
      await downloadExport(`/account/invoices/${encodeURIComponent(invoiceRef)}/receipt.pdf`, undefined, `Mizan-receipt-${invoiceRef}.pdf`);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Button size="sm" onClick={download} busy={busy} aria-label={`تنزيل إيصال ${invoiceRef}`}>
      {!busy && <Download />} الإيصال
    </Button>
  );
}

/** What an invoice is for: a plan and how long, a free period, or setup alone. */
export function paidFor(i: Pick<Invoice, "plan" | "cycle" | "months" | "method">): string {
  if (i.months === 0) return SETUP.label.ar;
  const length = i.method === COMPLIMENTARY ? "فترة مجانية" : i.months ? monthsText(i.months) : i.cycle === "annual" ? "سنوي" : "شهري";
  return `${planLabel(i.plan)} · ${length}`;
}

/** How an invoice reads: its amount, its state in words, and whether there is a receipt to download. */
function reading(i: Invoice) {
  const free = i.method === COMPLIMENTARY;
  const status = free && i.status === "paid" ? { label: "مجانية", tone: "info" as const } : INVOICE_STATUS[i.status] ?? { label: i.status, tone: "mute" as const };
  const setup = i.months === 0 ? undefined : i.items.find((x) => x.key === "setup");
  return {
    status,
    amount: free ? "مجانًا" : <Money value={i.amount_egp} className={i.status === "void" ? "text-mute line-through" : undefined} />,
    note: i.status === "void" ? `أُلغيت في ${date(i.voided_at)}، ولا تُحتسب`
      : free ? null
        : i.paid_at ? `${METHOD_LABEL[i.method] ?? i.method} · ${date(i.paid_at)}` : METHOD_LABEL[i.method] ?? i.method,
    period: i.months !== 0 && i.status !== "void" && i.period_end ? `${date(i.period_start)} ← ${date(i.period_end)}` : null,
    setup: setup && <>{SETUP.label.ar}: {setup.amount_egp ? <Money value={setup.amount_egp} /> : "مجانًا"}</>,
    receipt: i.status === "paid" && i.amount_egp > 0,
  };
}

export function InvoiceTable({ invoices, showWorkspace }: { invoices: Invoice[]; showWorkspace?: boolean }) {
  if (!invoices.length) return <Empty title="لا توجد فواتير بعد.">تظهر الفاتورة هنا عند الاشتراك أو التجديد.</Empty>;
  const rows = invoices.map((i) => ({ i, r: reading(i) }));
  const workspace = (i: Invoice) => (
    <Link to={`/workspaces/${i.workspace_id}`} className="font-semibold text-ink hover:text-wine hover:underline">
      {i.workspace_name ?? "—"}
    </Link>
  );
  return (
    <>
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-line text-start text-xs font-semibold text-mute">
              <th className="px-5 py-3 text-start font-semibold">الفاتورة</th>
              {showWorkspace && <th className="px-5 py-3 text-start font-semibold">مساحة العمل</th>}
              <th className="px-5 py-3 text-start font-semibold">مقابل</th>
              <th className="px-5 py-3 text-start font-semibold">المدة</th>
              <th className="px-5 py-3 text-start font-semibold">المبلغ</th>
              <th className="px-5 py-3 text-start font-semibold">الحالة</th>
              <th className="px-5 py-3"><span className="sr-only">الإيصال</span></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line-soft">
            {rows.map(({ i, r }) => (
              <tr key={i.ref}>
                <td className="px-5 py-3.5">
                  <div className="code text-[13px] whitespace-nowrap text-ink">{i.ref}</div>
                  <div className="mt-0.5 text-xs text-mute">{date(i.created_at)}</div>
                </td>
                {showWorkspace && <td className="px-5 py-3.5">{workspace(i)}</td>}
                <td className="px-5 py-3.5">
                  {paidFor(i)}
                  {r.setup && <div className="mt-0.5 text-xs text-mute">{r.setup}</div>}
                </td>
                <td className="px-5 py-3.5 text-ink-2">{r.period ?? "—"}</td>
                <td className="px-5 py-3.5 font-semibold text-ink">{r.amount}</td>
                <td className="px-5 py-3.5">
                  <Badge tone={r.status.tone}>{r.status.label}</Badge>
                  {r.note && <div className="mt-0.5 text-xs text-mute">{r.note}</div>}
                </td>
                <td className="px-5 py-3.5 text-end">{r.receipt && <ReceiptButton invoiceRef={i.ref} />}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="divide-y divide-line-soft md:hidden">
        {rows.map(({ i, r }) => (
          <li key={i.ref} className="grid gap-2 px-5 py-4 text-sm">
            <div className="flex items-start justify-between gap-3 font-semibold text-ink">
              <span>{paidFor(i)}</span>
              {r.amount}
            </div>
            {showWorkspace && <div>{workspace(i)}</div>}
            {r.setup && <div className="text-xs text-mute">{r.setup}</div>}
            {r.period && <div className="text-ink-2">{r.period}</div>}
            <div className="flex items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <Badge tone={r.status.tone}>{r.status.label}</Badge>
                {r.note && <span className="text-xs text-mute">{r.note}</span>}
              </div>
              {r.receipt && <ReceiptButton invoiceRef={i.ref} />}
            </div>
            <div className="code text-xs text-mute">{i.ref}</div>
          </li>
        ))}
      </ul>
    </>
  );
}

export default function Invoices() {
  const q = useInvoices();
  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <LoadError error={q.error} retry={() => q.refetch()} />;
  const paid = q.data.items.filter((i) => i.status === "paid").reduce((s, i) => s + i.amount_egp, 0);
  return (
    <>
      <PageHeader title="الفواتير" description={paid ? `إجمالي ما دفعته: ${money(paid)}` : "فواتير كل مساحات العمل في مكان واحد."} />
      <Panel flush>
        <InvoiceTable invoices={q.data.items} showWorkspace />
      </Panel>
    </>
  );
}
