// The manual journal entry form (ADR-014 D9): date, branch, memo and lines, with the balance shown
// as it is typed and the posting rules checked in the browser; saved as a draft, or saved and posted.
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Plus, Scale, X } from "lucide-react";
import { api } from "@/lib/api";
import { money } from "@/lib/format";
import { Button, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { AwayNote } from "@app/components/BranchNote";
import { useErpText } from "@app/lib/erpStrings";
import type { Draft, PostResult } from "../api";
import { AmountInput } from "@app/components/AmountInput";
import { allowedParties, emptyLine, type LineForm, lineIssues, losesLine, PARTY_LABEL, postable, requiredParty, todayCairo, toPayload, totals } from "../lib";
import { AccountSelect, PartySelect, useBranches, useChart } from "./shared";

function fromDraft(d: Draft): LineForm[] {
  return d.lines.map((l) => ({
    ...emptyLine(),
    account_id: l.account_id,
    debit: l.debit ? l.debit.toFixed(2) : "",
    credit: l.credit ? l.credit.toFixed(2) : "",
    party_type: l.party_type ?? "",
    party_id: l.party_id ?? "",
    warehouse_id: l.warehouse_id ?? "",
  }));
}

export function DraftForm({ open, draft, onClose }: { open: boolean; draft: Draft | null; onClose: () => void }) {
  const { locale, t, tf, lang } = useErpText();
  const qc = useQueryClient();
  const { toast } = useToast();
  const chart = useChart();
  const branches = useBranches();
  const [date, setDate] = useState(todayCairo());
  const [memo, setMemo] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [lines, setLines] = useState<LineForm[]>([emptyLine(), emptyLine()]);
  const [serverProblems, setServerProblems] = useState<string[]>([]);

  useEffect(() => {
    if (!open) return;
    setDate(draft?.date ?? todayCairo());
    setMemo(draft?.memo ?? "");
    setWarehouseId(draft?.warehouse_id ?? "");
    setLines(draft ? [...fromDraft(draft), emptyLine()] : [emptyLine(), emptyLine()]);
    setServerProblems(draft?.problems ?? []);
  }, [open, draft]);

  const choices = useMemo(() => postable(chart.rows), [chart.rows]);
  const sum = totals(lines);
  const issues = lineIssues(lines, chart.byId, locale);
  const loses = losesLine(lines);

  const setLine = (key: string, patch: Partial<LineForm>) =>
    setLines((all) => all.map((l) => (l.key === key ? { ...l, ...patch } : l)));

  const onAccount = (key: string, accountId: string) => {
    const role = chart.byId.get(accountId)?.role;
    const required = requiredParty(role);
    setLines((all) => all.map((l) => {
      if (l.key !== key) return l;
      const keep = l.party_type && allowedParties(role).includes(l.party_type);
      return { ...l, account_id: accountId, party_type: keep ? l.party_type : required ?? "", party_id: keep ? l.party_id : "" };
    }));
  };

  const save = useMutation({
    mutationFn: async (post: boolean) => {
      const body = toPayload({ date, memo, warehouse_id: warehouseId, lines });
      const saved = draft ? await api.put<Draft>(`/accounting/drafts/${draft.id}`, body) : await api.post<Draft>("/accounting/drafts", body);
      if (!post) return { saved, posted: null as PostResult | null };
      if (saved.problems.length) return { saved, posted: null };
      return { saved, posted: await api.post<PostResult>(`/accounting/drafts/${saved.id}/post`) };
    },
    onSuccess: ({ saved, posted }, post) => {
      qc.invalidateQueries({ queryKey: ["accounting"] });
      if (posted) {
        for (const key of ["customers", "suppliers", "safes", "wallets"]) qc.invalidateQueries({ queryKey: [key] });
        toast("success", tf("رُحِّل القيد {number}", { number: posted.entry.number }));
        onClose();
      } else if (post) {
        setServerProblems(saved.problems);
        toast("warning", t("حُفظت المسودة ولم تُرحَّل: راجع الملاحظات"));
      } else {
        toast("success", t("حُفظت المسودة"));
        onClose();
      }
    },
  });

  const shown = issues.length ? issues : serverProblems;

  return (
    <Modal open={open} onClose={onClose} title={draft ? t("تعديل قيد يومية (مسودة)") : t("قيد يومية جديد")} wide>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => { e.preventDefault(); if (!save.isPending && sum.filled && !loses) save.mutate(false); }}
      >
        {draft && <AwayNote what="القيد ده" branches={[draft.warehouse_id, ...draft.lines.map((l) => l.warehouse_id)]} />}
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label htmlFor="je-date" className="mb-1 block text-sm font-medium">{t("تاريخ القيد *")}</label>
            <Input id="je-date" type="date" required max={todayCairo()} value={date} onChange={(e) => setDate(e.target.value)} />
          </div>
          <div>
            <label htmlFor="je-branch" className="mb-1 block text-sm font-medium">{t("الفرع")}</label>
            <Select id="je-branch" value={warehouseId} onChange={(e) => setWarehouseId(e.target.value)}>
              <option value="">{t("— بدون فرع —")}</option>
              {branches.data?.map((b) => <option key={b.id} value={b.id} lang={lang(b.name)}>{b.name}</option>)}
            </Select>
            {warehouseId !== (draft?.warehouse_id ?? "") && <div className="mt-1"><AwayNote branches={[warehouseId]} /></div>}
          </div>
          <div>
            <label htmlFor="je-memo" className="mb-1 block text-sm font-medium">{t("البيان")}</label>
            <Input id="je-memo" maxLength={500} value={memo} onChange={(e) => setMemo(e.target.value)} placeholder={t("مثال: إثبات إهلاك الشهر")} />
          </div>
        </div>

        <div className="overflow-x-auto rounded-xl border border-line">
          <table className="w-full min-w-[640px] text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                <th className="p-2 text-start">{t("الحساب")}</th>
                <th className="p-2 text-start">{t("الطرف")}</th>
                <th className="w-28 p-2 text-start">{t("مدين")}</th>
                <th className="w-28 p-2 text-start">{t("دائن")}</th>
                <th className="w-8" />
              </tr>
            </thead>
            <tbody>
              {lines.map((l, i) => {
                const role = chart.byId.get(l.account_id)?.role;
                const parties = allowedParties(role);
                return (
                  <tr key={l.key} className="border-b border-line/60 align-top last:border-0">
                    <td className="p-2">
                      <AccountSelect value={l.account_id} onChange={(id) => onAccount(l.key, id)} rows={choices} className="min-w-52"
                                     placeholder={chart.isLoading ? t("جارٍ تحميل الدليل…") : t("— اختر الحساب —")} />
                    </td>
                    <td className="p-2">
                      {parties.length ? (
                        <div className="flex flex-col gap-1">
                          {parties.length > 1 && (
                            <Select value={l.party_type} onChange={(e) => setLine(l.key, { party_type: e.target.value as LineForm["party_type"], party_id: "" })}>
                              {parties.map((p) => <option key={p} value={p}>{t(PARTY_LABEL[p])}</option>)}
                            </Select>
                          )}
                          {!requiredParty(role) && !l.party_type ? (
                            <button type="button" className="text-start text-xs text-primary underline"
                                    onClick={() => setLine(l.key, { party_type: parties[0] })}>
                              + {t(PARTY_LABEL[parties[0]])}
                            </button>
                          ) : l.party_type ? (
                            <PartySelect type={l.party_type} value={l.party_id} onChange={(id) => setLine(l.key, { party_id: id })} className="min-w-40" />
                          ) : null}
                        </div>
                      ) : (
                        <span className="text-xs text-muted">—</span>
                      )}
                    </td>
                    <td className="p-2">
                      <AmountInput quiet className="text-center" aria-label={tf("مدين السطر {n}", { n: i + 1 })} placeholder="0.00"
                                   value={l.debit} onChange={(debit) => setLine(l.key, { debit, ...(debit ? { credit: "" } : {}) })} />
                    </td>
                    <td className="p-2">
                      <AmountInput quiet className="text-center" aria-label={tf("دائن السطر {n}", { n: i + 1 })} placeholder="0.00"
                                   value={l.credit} onChange={(credit) => setLine(l.key, { credit, ...(credit ? { debit: "" } : {}) })} />
                    </td>
                    <td className="p-2">
                      <button type="button" aria-label={t("حذف السطر")} className="rounded p-1 text-destructive hover:bg-elevated disabled:opacity-40"
                              disabled={lines.length <= 2} onClick={() => setLines((all) => all.filter((x) => x.key !== l.key))}>
                        <X size={16} />
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Button type="button" variant="outline" size="sm" onClick={() => setLines((all) => [...all, emptyLine()])}>
            <Plus className="size-4" /> {t("سطر")}
          </Button>
          <div
            role="status"
            className={`flex flex-wrap items-center gap-4 rounded-xl border px-4 py-2 text-sm ${
              sum.balanced ? "border-success/40 bg-success/10" : "border-warning/40 bg-warning/10"
            }`}
          >
            <span>{t("مدين")} <b className="num">{money(sum.debit)}</b></span>
            <span>{t("دائن")} <b className="num">{money(sum.credit)}</b></span>
            {sum.balanced ? (
              <span className="flex items-center gap-1 font-bold"><CheckCircle2 className="size-4" /> {t("متوازن")}</span>
            ) : (
              <span className="flex items-center gap-1 font-bold"><Scale className="size-4" /> {t("الفرق")} <span className="num">{money(sum.difference.abs())}</span></span>
            )}
          </div>
        </div>

        {shown.length > 0 && (
          <ul className="list-inside list-disc rounded-xl border border-line bg-elevated/50 p-3 text-xs leading-6 text-muted">
            {shown.map((p) => <li key={p}>{p}</li>)}
          </ul>
        )}
        {save.isError && <ErrorBox message={(save.error as Error).message} />}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="outline" disabled={save.isPending || !sum.filled || loses}>
            {save.isPending && !save.variables ? <Spinner /> : t("حفظ كمسودة")}
          </Button>
          <Button type="button" disabled={save.isPending || issues.length > 0} onClick={() => save.mutate(true)}>
            {save.isPending && save.variables ? <Spinner /> : t("حفظ وترحيل")}
          </Button>
          <span className="self-center text-xs text-muted">
            {t("المسودة لا تؤثر على الأرصدة. الترحيل يسجل القيد في الدفاتر ويحرّك أرصدة العملاء والموردين والخزائن المذكورة فيه.")}
          </span>
        </div>
      </form>
    </Modal>
  );
}
