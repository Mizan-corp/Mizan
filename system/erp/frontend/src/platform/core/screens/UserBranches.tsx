import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button, ErrorBox, Modal, Spinner } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import "./usersStrings";

export interface BranchRef { id: string; name: string }
/** What the users list says about a user's branches (#171). */
export interface UserBranchInfo { branches?: BranchRef[]; all_branches?: boolean; sees_accounts?: boolean; needs_branch?: boolean }

/** Work done in a branch: a role with one of these and without `supervise` can't start without one
 * (the server's BRANCH_PERMISSIONS). */
const BRANCH_PERMISSIONS = ["pos", "shifts", "shifts:own", "sales", "inventory", "operations"];
export const reachesAllBranches = (grants: string[]) => grants.includes("supervise");
export const worksInBranch = (grants: string[]) => !reachesAllBranches(grants) && grants.some((g) => BRANCH_PERMISSIONS.includes(g));

/** An accountant's branches aren't what they see but where they may change something. */
const ACCOUNTS = "يشوف حسابات كل الفروع، ويضيف ويعدّل في الفروع المختارة وحدها.";
const seesAccounts = (grants: string[]) => grants.includes("finance") || grants.includes("reports:finance");

export function useBranches() {
  return useQuery({ queryKey: ["warehouses"], queryFn: () => api.get<BranchRef[]>("/stock/warehouses") });
}

export function BranchPicker({ branches, value, onChange, required = false }: {
  branches: BranchRef[]; value: string[]; onChange: (ids: string[]) => void; required?: boolean;
}) {
  const { t, lang } = useErpText();
  return (
    <fieldset>
      <legend className="mb-1 text-sm font-medium">{t(required ? "الفروع التي يعمل فيها *" : "الفروع التي يعمل فيها")}</legend>
      <div className="grid max-h-[40vh] grid-cols-1 gap-2 overflow-y-auto sm:grid-cols-2">
        {branches.map((b) => {
          const on = value.includes(b.id);
          return (
            <label key={b.id} className={`flex min-h-11 cursor-pointer items-center gap-2 rounded-lg border p-2.5 text-sm transition-colors ${on ? "border-primary bg-primary/10 font-bold text-primary" : "border-line hover:bg-secondary/40"}`}>
              <input type="checkbox" checked={on} onChange={(e) => onChange(e.target.checked ? [...value, b.id] : value.filter((x) => x !== b.id))} />
              <span className="truncate" lang={lang(b.name)}>{b.name}</span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

/** The branches in the new-user form: chosen when there are several, given by itself when there is one. */
export function NewUserBranches({ branches, grants, value, onChange }: {
  branches: BranchRef[]; grants: string[]; value: string[]; onChange: (ids: string[]) => void;
}) {
  const { t, tf } = useErpText();
  const note = (text: string) => <p className="text-sm text-muted-foreground">{text}</p>;
  if (reachesAllBranches(grants)) return note(t("هذا الدور يعمل في كل الفروع."));
  if (!worksInBranch(grants) && branches.length < 2) return null;
  if (!branches.length) return note(t("لا يوجد فرع بعد. أول فرع تضيفه من «الفروع والمخازن» يُسند إليه تلقائيًا."));
  if (branches.length === 1) return note(tf("يعمل في «{name}»، الفرع الوحيد في المنشأة.", { name: branches[0].name }));
  const required = worksInBranch(grants);
  return (
    <div className="flex flex-col gap-1">
      <BranchPicker branches={branches} value={value} onChange={onChange} required={required} />
      {seesAccounts(grants) && note(t(ACCOUNTS))}
      {required && !value.length && note(t("اختر فرعًا واحدًا على الأقل: بدونه لا يستطيع البيع أو العمل على المخزون."))}
    </div>
  );
}

export function UserBranchesDialog({ user, onClose }: { user: { id: string; full_name: string } & UserBranchInfo; onClose: () => void }) {
  const qc = useQueryClient();
  const { t, tf } = useErpText();
  const branches = useBranches();
  const [ids, setIds] = useState<string[]>(() => (user.branches ?? []).map((b) => b.id));
  const save = useMutation({
    mutationFn: () => api.put(`/users/${user.id}/warehouses`, { warehouse_ids: ids }),
    onSuccess: () => {
      onClose();
      qc.invalidateQueries({ queryKey: ["users"] });
      qc.invalidateQueries({ queryKey: ["warehouses"] });
    },
  });
  return (
    <Modal open onClose={onClose} title={tf("الفروع — {name}", { name: user.full_name })}>
      <form onSubmit={(e) => { e.preventDefault(); if (!save.isPending) save.mutate(); }} className="flex flex-col gap-4">
        <p className="text-sm text-muted-foreground">
          {t(user.all_branches
            ? "دوره يصل إلى كل الفروع الآن. ما تختاره هنا يُطبَّق إذا عمل بدور آخر."
            : user.sees_accounts ? ACCOUNTS
            : "يبيع ويفتح ورديته ويعمل على المخزون في الفروع المختارة وحدها.")}
        </p>
        {branches.isPending ? <Spinner /> : branches.isError ? (
          <ErrorBox message={(branches.error as Error).message} onRetry={() => branches.refetch()} />
        ) : branches.data.length ? (
          <BranchPicker branches={branches.data} value={ids} onChange={setIds} />
        ) : (
          <p className="text-sm">{t("لا يوجد فرع بعد. أول فرع تضيفه من «الفروع والمخازن» يُسند إليه تلقائيًا.")}</p>
        )}
        {save.isError && <ErrorBox message={(save.error as Error).message} />}
        <Button type="submit" className="h-10 w-full font-bold" disabled={save.isPending || !branches.data?.length}>
          {save.isPending ? <Spinner /> : t("حفظ الفروع")}
        </Button>
      </form>
    </Modal>
  );
}
