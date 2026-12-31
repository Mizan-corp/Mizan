import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Upload } from "lucide-react";
import { Badge } from "@/components/kit/badge";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime, longDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Editor } from "@app/framework/settings/Editor";
import { HELP, PANEL, ROW, RowsLoading } from "@app/framework/settings/SettingRow";
import { countForm } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { PackageReview, type Summary } from "../components/PackageReview";
import "../communityStrings";

interface AddOn {
  id: string; name: string; version: string; developer: string; entities: { id: string; name: string }[]; scopes: string[]; sends_to: string | null; installed_at: string | null;
}
interface Delivery { id: string; event: string; status: "pending" | "delivered" | "failed"; attempts: number; last_status_code: number | null; last_error: string | null; created_at: string }
type Doing = { what: "key" | "log" | "remove"; to: AddOn };

const READS: Record<string, string> = {
  "customers:read": "العملاء", "customers:write": "العملاء، وبتضيف وتعدّل فيهم", "suppliers:read": "الموردين", "products:read": "الأصناف وأسعارها",
  "stock:read": "أرصدة المخزون", "sales:read": "الفواتير", "employees:read": "الموظفين", "branches:read": "الفروع",
};
const HEARS: Record<string, string> = {
  "sale.confirmed": "فاتورة تتأكد", "sale.returned": "حاجة ترجع", "customer.created": "عميل يتضاف", "product.updated": "صنف يتعدّل",
  "record.created": "سجل من سجلاتها يتضاف", "record.updated": "سجل من سجلاتها يتعدّل",
};
/** Inside a sentence, or of a delivery: said differently on other screens, so not in the shared words. */
const OWN = { "العملاء": "customers", "الموردين": "suppliers", "الفواتير": "invoices", "الموظفين": "employees", "الفروع": "branches", "وصل": "Delivered" };
const SENT: Record<Delivery["status"], { said: string; variant: "success" | "warning" | "destructive" }> = {
  delivered: { said: "وصل", variant: "success" }, pending: { said: "بنبعته تاني", variant: "warning" }, failed: { said: "ماوصلش", variant: "destructive" },
};
const TRIES = ["محاولة واحدة", "محاولتين", "{n} محاولات", "{n} محاولة"];
const at = (id: string) => `/community/modules/${encodeURIComponent(id)}`;

/** The add-ons from outside Mizan: what each reads and is told, and installing one from its file. */
export default function Installed() {
  const { t, tf, en } = useErpText(OWN);
  const { toast } = useToast();
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [asked, setAsked] = useState<{ file: File; summary: Summary } | null>(null);
  const [agreed, setAgreed] = useState(false);
  const [doing, setDoing] = useState<Doing | null>(null);
  const list = useQuery({ queryKey: ["community-installed"], queryFn: () => api.get<{ items: AddOn[] }>("/community/modules") });
  const listed = (words: string[]) => new Intl.ListFormat(en ? "en" : "ar", { type: "conjunction" }).format(words);
  const failed = (e: unknown) => toast("error", (e as Error).message || t("ماتمّتش. جرّب تاني."));
  const form = (file: File) => { const f = new FormData(); f.append("file", file); return f; };

  const inspect = useMutation({
    mutationFn: async (file: File) => ({ file, summary: await api.postForm<Summary>("/community/packages/inspect", form(file)) }),
    onSuccess: (r) => { setAgreed(false); setAsked(r); },
    onError: failed,
  });
  const install = useMutation({
    mutationFn: ({ file, summary }: { file: File; summary: Summary }) => {
      const f = form(file);
      f.append("approved_scopes", JSON.stringify(summary.scopes.map((s) => s.id)));
      return api.postForm<AddOn>("/community/packages/install", f);
    },
    onSuccess: (m) => { toast("success", tf("«{name}» اتركّبت", { name: m.name })); setAsked(null); void qc.invalidateQueries(); },
    onError: failed,
  });

  const under = (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <input ref={input} type="file" accept=".mzm,application/zip" hidden onChange={(e) => { const file = e.target.files?.[0]; if (file) inspect.mutate(file); e.target.value = ""; }} />
      <Button variant="outline" className="h-11 bg-card md:h-10" disabled={inspect.isPending} onClick={() => input.current?.click()}>
        {inspect.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Upload className="size-4" aria-hidden />}{t("ركّب إضافة من ملف")}
      </Button>
      <span className="text-[13px] text-muted-foreground">{t("بنوريك هتقرا إيه قبل ما توافق.")}</span>
    </div>
  );
  return (
    <div className="max-w-[47.5rem] space-y-4">
      {list.isPending ? <RowsLoading panels={[2]} /> : list.isError ? (
        <div role="alert" className={cn(PANEL, "flex flex-wrap items-center justify-between gap-3 p-4 text-sm")}>
          {t("الإضافات ماتحمّلتش.")}<Button variant="outline" className="h-11 bg-card md:h-10" onClick={() => void list.refetch()}>{t("جرّب تاني")}</Button>
        </div>
      ) : (
        <div className={PANEL}>
          {!list.data.items.length && <p className={cn(ROW, "text-muted-foreground")}>{t("مفيش إضافات من بره ميزان.")}</p>}
          {list.data.items.map((m) => {
            const reads = m.scopes.filter((s) => !s.startsWith("events:")).map((s) => t(READS[s] ?? s)), hears = m.scopes.filter((s) => s.startsWith("events:")).map((s) => t(HEARS[s.slice(7)] ?? s.slice(7)));
            return (
              <div key={m.id} className={cn(ROW, "space-y-2")}>
                <div>
                  <p className="font-medium"><bdi>{m.name}</bdi> <span dir="ltr" className="ms-1 text-[13px] font-normal text-muted-foreground">{m.version}</span></p>
                  <p className={HELP}>{m.installed_at ? tf("من {who}، اتركّبت يوم {date}.", { who: m.developer, date: longDate(m.installed_at) }) : tf("من {who}.", { who: m.developer })}</p>
                </div>
                <p className="text-[13px]">
                  <b className="font-medium">{t("بتقرا:")}</b> {reads.length ? listed(reads) : t("سجلاتها هي بس")}.
                  {hears.length > 0 && <> <b className="font-medium">{t("بتتبلّغ لما:")}</b> {listed(hears)}.</>}
                  {m.sends_to && <> <b className="font-medium">{t("على سيرفر:")}</b> <bdi dir="ltr">{m.sends_to}</bdi></>}
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="outline" className="h-11 bg-card md:h-10" aria-label={tf("مفتاح الربط لـ «{name}»", { name: m.name })} onClick={() => setDoing({ what: "key", to: m })}>{t("مفتاح الربط")}</Button>
                  <Button variant="outline" className="h-11 bg-card md:h-10" aria-label={tf("سجل الإرسال لـ «{name}»", { name: m.name })} onClick={() => setDoing({ what: "log", to: m })}>{t("سجل الإرسال")}</Button>
                  <Button variant="ghost" className="h-11 text-destructive-ink md:h-10" aria-label={tf("شيل «{name}»", { name: m.name })} onClick={() => setDoing({ what: "remove", to: m })}>{t("شيلها")}</Button>
                </div>
              </div>
            );
          })}
        </div>
      )}
      {under}

      <Editor open={!!asked} onClose={() => setAsked(null)} title={asked ? tf(asked.summary.installed_version ? "نحدّث «{name}»؟" : "نركّب «{name}»؟", { name: asked.summary.name }) : ""}>
        {asked && (
          <div className="space-y-4 text-sm">
            <PackageReview summary={asked.summary} agreed={agreed} onAgree={setAgreed} />
            <div className="flex gap-2">
              <Button className="h-11 md:h-10" disabled={!agreed || install.isPending} onClick={() => install.mutate(asked)}>
                {install.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}{t(asked.summary.installed_version ? "حدّثها" : "ركّبها")}
              </Button>
              <Button variant="ghost" className="h-11 md:h-10" onClick={() => setAsked(null)}>{t("إلغاء")}</Button>
            </div>
          </div>
        )}
      </Editor>
      <Editor open={doing?.what === "key"} onClose={() => setDoing(null)} title={doing ? tf("مفتاح الربط لـ «{name}»", { name: doing.to.name }) : ""}>{doing && <Key of={doing.to} onError={failed} />}</Editor>
      <Editor open={doing?.what === "log"} onClose={() => setDoing(null)} title={doing ? tf("اللي اتبعت لسيرفر «{name}»", { name: doing.to.name }) : ""}>{doing && <Log of={doing.to} />}</Editor>
      <Editor open={doing?.what === "remove"} onClose={() => setDoing(null)} title={doing ? tf("تشيل «{name}»؟", { name: doing.to.name }) : ""}>
        {doing && <Remove of={doing.to} onError={failed} onDone={() => { toast("success", tf("«{name}» اتشالت", { name: doing.to.name })); setDoing(null); void qc.invalidateQueries(); }} onCancel={() => setDoing(null)} />}
      </Editor>
    </div>
  );
}

function Key({ of, onError }: { of: AddOn; onError: (e: unknown) => void }) {
  const { t, tf } = useErpText();
  const { toast } = useToast();
  const make = useMutation({ mutationFn: () => api.post<{ token: string; webhook_secret: string }>(`${at(of.id)}/token`), onError });
  if (!make.data) return (
    <div className="space-y-4 text-sm">
      <p>{t("سيرفر المطوّر بيحتاجه عشان يوصل للي وافقت عليه. مفتاح جديد بيوقّف اللي قبله على طول.")}</p>
      <Button className="h-11 md:h-10" disabled={make.isPending} onClick={() => make.mutate()}>{make.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}{t("اعمل مفتاح جديد")}</Button>
    </div>
  );
  return (
    <div className="space-y-4 text-sm">
      <p>{t("انسخهم دلوقتي وابعتهم للمطوّر. المفتاح مش هيظهر تاني.")}</p>
      {([[t("مفتاح الربط"), make.data.token], [t("سر التوقيع"), make.data.webhook_secret]] as const).map(([name, value]) => (
        <div key={name}>
          <p className="font-medium">{name}</p>
          <div className="mt-1 flex items-center gap-2">
            <code dir="ltr" className="min-w-0 flex-1 rounded-lg border border-border bg-secondary/50 px-3 py-2 text-[13px] break-all">{value}</code>
            <Button variant="outline" className="h-11 bg-card md:h-10" aria-label={tf("انسخ {name}", { name })} onClick={() => void navigator.clipboard.writeText(value).then(() => toast("success", t("اتنسخ")))}>{t("انسخه")}</Button>
          </div>
        </div>
      ))}
    </div>
  );
}

function Log({ of }: { of: AddOn }) {
  const { t, en } = useErpText(OWN);
  const log = useQuery({ queryKey: ["community-deliveries", of.id], queryFn: () => api.get<{ items: Delivery[] }>(`${at(of.id)}/deliveries`) });
  if (log.isPending) return <Skeleton className="h-32 w-full" role="status" aria-label={t("جاري التحميل")} />;
  if (log.isError) return <p role="alert" className="text-sm">{t("السجل ماتحمّلش.")} <Button variant="link" className="h-11 px-1 underline md:h-9" onClick={() => void log.refetch()}>{t("جرّب تاني")}</Button></p>;
  if (!log.data.items.length) return <p className="text-sm text-muted-foreground">{t("لسه مفيش حاجة اتبعتت.")}</p>;
  const tries = (n: number) => (en ? `${n} ${n === 1 ? "try" : "tries"}` : TRIES[countForm(n)].replace("{n}", String(n)));
  return (
    <ul className="divide-y divide-border text-sm">
      {log.data.items.map((d) => (
        <li key={d.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2.5">
          <span>{t(HEARS[d.event] ?? d.event)}</span>
          <Badge variant={SENT[d.status].variant}>{t(SENT[d.status].said)}</Badge>
          <span className="w-full text-[13px] text-muted-foreground">
            {dateTime(d.created_at)}{d.attempts > 1 && ` · ${tries(d.attempts)}`}
            {d.status !== "delivered" && (d.last_status_code || d.last_error) && <> · <bdi dir="ltr">{d.last_status_code ? `HTTP ${d.last_status_code}` : d.last_error}</bdi></>}
          </span>
        </li>
      ))}
    </ul>
  );
}

function Remove({ of, onDone, onError, onCancel }: { of: AddOn; onDone: () => void; onError: (e: unknown) => void; onCancel: () => void }) {
  const { t } = useErpText();
  const [forGood, setForGood] = useState(false);
  const remove = useMutation({ mutationFn: (withRecords: boolean) => api.del(`${at(of.id)}${withRecords ? "?delete_records=true" : ""}`), onSuccess: onDone, onError });
  return (
    <div className="space-y-4 text-sm">
      <fieldset className="space-y-2">
        <legend className="mb-2">{t("شاشاتها هتختفي. وسجلاتها؟")}</legend>
        {([[false, "سيبها محفوظة", "لو ركّبتها تاني بترجع زي ما كانت."], [true, "امسحها خالص", "مش هترجع تاني."]] as const).map(([value, name, about]) => (
          <label key={name} className="flex cursor-pointer items-start gap-3 rounded-lg border border-border p-3 has-checked:border-primary has-checked:ring-1 has-checked:ring-primary">
            <input type="radio" name="records" checked={forGood === value} onChange={() => setForGood(value)} className="mt-1 size-4 accent-primary" />
            <span><span className="block font-medium">{t(name)}</span><span className="block text-[13px] text-muted-foreground">{t(about)}</span></span>
          </label>
        ))}
      </fieldset>
      <div className="flex gap-2">
        <Button variant="destructive" className="h-11 md:h-10" disabled={remove.isPending} onClick={() => remove.mutate(forGood)}>{remove.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}{t(forGood ? "شيلها وامسح سجلاتها" : "شيلها")}</Button>
        <Button variant="ghost" className="h-11 md:h-10" onClick={onCancel}>{t("إلغاء")}</Button>
      </div>
    </div>
  );
}
