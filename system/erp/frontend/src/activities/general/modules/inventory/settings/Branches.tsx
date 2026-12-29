import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus } from "lucide-react";
import { useId, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { ErrorBox, useToast } from "@/components/ui";
import { SampleTag } from "@app/components/SampleTag";
import { useDeclared } from "@app/framework/settings/data";
import { Editor } from "@app/framework/settings/Editor";
import { Choices, FIELD } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import "./strings";

type Kind = "showroom" | "warehouse";
interface Branch {
  id: string; code: string; name: string; warehouse_type: Kind; is_active: boolean; address: string; phone: string;
  /** Who works there, by name. */
  people: string[];
  /** How many items it still has a balance of. */
  stock: number;
  open_shift: boolean;
  is_demo: boolean;
}
interface Answer { branches: Branch[]; limit: number | null }
type Form = Pick<Branch, "name" | "warehouse_type" | "address" | "phone">;

const KINDS: { value: Kind; label: string; label_en: string }[] = [{ value: "showroom", label: "محل بيع", label_en: "Sells" }, { value: "warehouse", label: "مخزن", label_en: "Store room" }];
const NEW: Form = { name: "", warehouse_type: "showroom", address: "", phone: "" };

/** The branches and stores: each with who works in it, and its own address and phone for the receipts it prints. */
export default function Branches() {
  const { t, tf, en } = useErpText();
  const tx = useDeclared();
  const list = useQuery({ queryKey: ["branches-settings"], queryFn: () => api.get<Answer>("/inventory/branches") });
  const [editing, setEditing] = useState<{ branch?: Branch } | null>(null);
  // The last one opened stays drawn while the editor closes.
  const [shown, setShown] = useState<{ branch?: Branch }>({});
  const edit = (branch?: Branch) => { setShown({ branch }); setEditing({ branch }); };

  if (list.isPending) return <div className="max-w-[47.5rem] space-y-3" role="status" aria-label={t("جاري التحميل")}><Skeleton className="h-40 w-full rounded-lg" /><Skeleton className="h-10 w-36" /></div>;
  if (list.isError) return <div className="max-w-[47.5rem]"><ErrorBox message={t("الفروع ماتحمّلتش.")} onRetry={() => list.refetch()} /></div>;
  const { branches, limit } = list.data;
  const used = branches.filter((b) => b.is_active).length, full = limit !== null && used >= limit;

  return (
    <div className="max-w-[47.5rem]">
      {branches.length > 0 ? (
        <ul className="overflow-hidden rounded-lg border border-border bg-card">
          {branches.map((b) => (
            <li key={b.id} className="border-t border-border first:border-t-0">
              <button type="button" onClick={() => edit(b)}
                className="flex min-h-15 w-full items-center justify-between gap-5 px-4 py-3 text-start text-sm transition-colors hover:bg-secondary/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring sm:px-5">
                <span className="min-w-0">
                  <span className={cn("block font-medium", !b.is_active && "text-muted-foreground")}>
                    <bdi>{b.name}</bdi> <SampleTag show={b.is_demo} />{!b.is_active && <span className="ms-2 rounded-full bg-secondary px-2 py-0.5 text-xs font-normal text-secondary-foreground">{t("متوقف")}</span>}
                  </span>
                  <span className="line-clamp-2 text-[13px] leading-relaxed text-muted-foreground">
                    {[tx(KINDS.find((k) => k.value === b.warehouse_type)!, "label"), b.people.join(en ? ", " : "، ")].filter(Boolean).join(" · ")}
                  </span>
                  {b.address && <bdi className="line-clamp-2 text-[13px] leading-relaxed text-muted-foreground">{b.address}</bdi>}
                </span>
                <Pencil className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="rounded-lg border border-dashed border-border px-5 py-8 text-center text-sm text-muted-foreground">{t("لسه مفيش فروع. ضيف أول فرع عشان تقدر تبيع منه.")}</p>
      )}
      <div className="mt-3.5 flex flex-wrap items-center gap-x-3.5 gap-y-2">
        <Button variant={branches.length ? "outline" : "default"} className={cn("h-11 px-4 md:h-10", branches.length > 0 && "bg-card")} disabled={full} onClick={() => edit()}><Plus className="size-4" aria-hidden />{t("فرع جديد")}</Button>
        {limit !== null && (
          <p className="text-[13px] text-muted-foreground">
            {full ? tf("باقتك فيها {limit}، وكلهم مستخدمين. عشان تضيف فرع، كبّر الباقة أو وقّف فرع.", { limit: counted(limit, en) }) : tf("باقتك فيها {limit}، مستخدم منهم {used}.", { limit: counted(limit, en), used })}
          </p>
        )}
      </div>
      <Editor title={shown.branch?.name ?? t("فرع جديد")} open={!!editing} onClose={() => setEditing(null)}>
        <BranchForm key={shown.branch?.id ?? "new"} branch={shown.branch} last={used === 1 && !!shown.branch?.is_active} full={full} onDone={() => setEditing(null)} />
      </Editor>
    </div>
  );
}

const counted = (n: number, en: boolean) => (en ? `${n} ${n === 1 ? "branch" : "branches"}` : n === 1 ? "فرع واحد" : n === 2 ? "فرعين" : `${n} ${n <= 10 ? "فروع" : "فرع"}`);

function BranchForm({ branch, last, full, onDone }: { branch?: Branch; last: boolean; full: boolean; onDone: () => void }) {
  const { t, tf, en } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const id = useId();
  const [form, setForm] = useState<Form>(branch ? { name: branch.name, warehouse_type: branch.warehouse_type, address: branch.address, phone: branch.phone } : NEW);
  const [nameless, setNameless] = useState(false);
  const write = useMutation({
    mutationFn: (body: Partial<Form> & { is_active?: boolean }) => (branch ? api.put(`/stock/warehouses/${branch.id}`, body) : api.post("/stock/warehouses", body)),
    onSuccess: (_, body) => {
      toast("success", body.is_active === undefined ? t("اتحفظ") : tf(body.is_active ? "«{name}» رجع يشتغل." : "«{name}» اتوقف.", { name: branch!.name }));
      // The branch switcher, the till and the settings' first page all count them.
      void qc.invalidateQueries();
      onDone();
    },
  });
  const refused = write.error instanceof ApiError ? (write.error.body as { problems?: Record<string, { ar: string; en: string }> } | undefined)?.problems?.phone : undefined;
  const why = refused && (en ? refused.en : refused.ar);
  const field = (key: "name" | "address" | "phone", label: string, more: React.ComponentProps<"input"> = {}, problem?: string) => (
    <div>
      <label htmlFor={`${id}-${key}`} className="mb-1.5 block text-sm font-medium">{label}</label>
      <input id={`${id}-${key}`} dir={form[key] ? "auto" : undefined} autoComplete="off" value={form[key]} onChange={(e) => { setForm({ ...form, [key]: e.target.value }); setNameless(false); }}
        aria-invalid={problem ? true : undefined} aria-describedby={problem ? `${id}-${key}-why` : undefined} {...more} className={cn(FIELD, "h-11 md:h-10", more.className)} />
      {problem && <p id={`${id}-${key}-why`} role="alert" className="mt-1.5 text-[13px] text-destructive-ink">{problem}</p>}
    </div>
  );
  // What stands between a branch and being stopped, said before it's tried.
  const held = !branch?.is_active ? "" : branch.open_shift ? t("فيه وردية مفتوحة. اقفلها قبل ما توقفه.")
    : branch.stock > 0 ? t("لسه فيه بضاعة. حوّلها لفرع تاني قبل ما توقفه.") : last ? t("ده الفرع الوحيد الشغّال، ومن غيره مش هتقدر تبيع.") : "";

  return (
    <form noValidate className="space-y-4" onSubmit={(e) => {
      e.preventDefault();
      if (!form.name.trim()) { setNameless(true); document.getElementById(`${id}-name`)?.focus(); return; }
      if (!write.isPending) write.mutate({ ...form, name: form.name.trim() });
    }}>
      {field("name", t("اسم الفرع"), { maxLength: 128, autoFocus: !branch }, nameless ? t("اكتب اسم الفرع.") : undefined)}
      <div role="radiogroup" aria-labelledby={`${id}-kind`}>
        <p id={`${id}-kind`} className="mb-1.5 text-sm font-medium">{t("بيبيع ولا تخزين بس؟")}</p>
        <Choices<Kind> short value={form.warehouse_type} onChange={(warehouse_type) => setForm({ ...form, warehouse_type })}
          options={KINDS} />
      </div>
      {field("address", t("عنوان الفرع على الإيصال"), { maxLength: 300, placeholder: t("فاضي: بنطبع عنوان المحل") })}
      {field("phone", t("تليفون الفرع"), { maxLength: 40, dir: "ltr", inputMode: "tel", placeholder: t("فاضي: بنطبع تليفون المحل"), className: "rtl:text-right" }, why)}
      {write.isError && !why && <p role="alert" className="text-[13px] text-destructive-ink">{(write.error as Error).message || t("ماتحفظش. جرّب تاني.")}</p>}
      <div className="flex flex-wrap items-center gap-2 pt-1">
        <Button type="submit" className="h-11 min-w-24 px-7 md:h-10 md:px-4" disabled={write.isPending}>{t(write.isPending ? "بنحفظ…" : "احفظ")}</Button>
        <Button type="button" variant="outline" className="h-11 bg-card px-6 md:h-10 md:px-4" onClick={onDone}>{t("إلغاء")}</Button>
        {branch && (
          <Button type="button" variant="ghost" className={cn("ms-auto h-11 md:h-10", branch.is_active && "text-destructive-ink hover:text-destructive-ink")} disabled={!!held || write.isPending || (!branch.is_active && full)}
            aria-describedby={held ? `${id}-held` : undefined} onClick={() => write.mutate({ is_active: !branch.is_active })}>{t(branch.is_active ? "وقّف الفرع" : "شغّله تاني")}</Button>
        )}
      </div>
      {held && <p id={`${id}-held`} className="text-[13px] text-muted-foreground">{held}</p>}
    </form>
  );
}
