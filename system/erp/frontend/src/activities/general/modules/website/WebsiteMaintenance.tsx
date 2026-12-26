/**
 * Website tab maintenance section: the merchant surface for repair-tracking records.
 * The records are website-side (G11): a device that arrived by phone or in person is
 * booked here, moved along the fixed repair ladder and cancelled when it is wrong -
 * editing the booking itself and deleting stay out of v1
 * (docs/studio-maintenance-tracking-design.md, D3). The visitor side is the published
 * tracking block; nothing in this panel is public.
 *
 * Built to the Arabic mockup Ammar approved on 2026-12-05 8:29 AM, with the two fixes he
 * was told about: the step column header reads "المرحلة", and the current-step label in
 * the change-step dialog sits on its own line above the ladder instead of overlapping it.
 * The step call also carries the customer-visible and the internal note (#217).
 */
import { useCallback, useEffect, useState } from "react";
import { Plus, RefreshCw } from "lucide-react";
import { ListState } from "@/components/app/shared";
import { Badge } from "@/components/kit/badge";
import { Button } from "@/components/kit/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/kit/dialog";
import { Input } from "@/components/kit/input";
import { Textarea } from "@/components/kit/textarea";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/kit/table";
import { getUILang, useUILang } from "@app/platform/site/studio/uiStrings";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { createSiteMaintenanceClient, type MaintenanceRequest } from "./siteMaintenance";
import { inLang } from "./websiteStrings";

// The ladder the visitor sees (app/platform/site/render.py TRACK_STEP_LABELS, ar).
const STEP_LABELS: Record<string, string> = {
  received: "تم الاستلام",
  diagnosis: "الفحص والتشخيص",
  waiting_parts: "بانتظار قطع غيار",
  repairing: "جارٍ الإصلاح",
  ready: "جاهز للاستلام",
  delivered: "تم التسليم",
  cancelled: "ملغي",
};

// Filter chips carry the short form so all eight fit on one row (mockup).
const STEP_CHIPS: Record<string, string> = {
  received: "تم الاستلام",
  diagnosis: "الفحص",
  waiting_parts: "بانتظار قطع",
  repairing: "جار الإصلاح",
  ready: "جاهز",
  delivered: "تم التسليم",
  cancelled: "ملغي",
};

const STEP_BADGE: Record<string, "secondary" | "outline" | "warning" | "info" | "success" | "destructive"> = {
  received: "secondary",
  diagnosis: "outline",
  waiting_parts: "warning",
  repairing: "info",
  ready: "success",
  delivered: "secondary",
  cancelled: "destructive",
};

function stepLabel(key: string): string {
  return t(STEP_LABELS[key] ?? key);
}

function badgeVariant(key: string) {
  return STEP_BADGE[key] ?? "secondary";
}

function updatedLabel(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const today = new Date();
  const startOf = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((startOf(today) - startOf(d)) / 86_400_000);
  // Latin digits in both languages, like the ERP's other dates (lib/format).
  const locale = getUILang() === "en" ? "en-GB" : "ar-EG-u-nu-latn";
  if (days === 0) {
    return tf("اليوم {time}", { time: d.toLocaleTimeString(locale, { hour: "numeric", minute: "2-digit" }) });
  }
  if (days === 1) return t("أمس");
  return d.toLocaleDateString(locale, { day: "numeric", month: "long" });
}

function currentKey(row: MaintenanceRequest): string {
  return row.cancelled ? "cancelled" : row.step_key;
}

export default function WebsiteMaintenance({ apiBase }: { apiBase: string }) {
  const lang = useUILang();
  const dir = lang === "en" ? "ltr" : "rtl";
  const [rows, setRows] = useState<MaintenanceRequest[] | null>(null);
  const [steps, setSteps] = useState<string[]>([]);
  const [status, setStatus] = useState<"loading" | "error" | "ready">("loading");
  const [filter, setFilter] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [savingId, setSavingId] = useState<string | null>(null);
  const api = createSiteMaintenanceClient({ baseUrl: apiBase });

  // Typing reloads once the box settles, not on every keystroke.
  useEffect(() => {
    const timer = setTimeout(() => setQuery(search.trim()), 250);
    return () => clearTimeout(timer);
  }, [search]);

  const load = useCallback(async () => {
    setStatus("loading");
    try {
      const out = await api.list({ step: filter, search: query });
      setRows(out.items);
      setSteps(out.steps);
      setStatus("ready");
    } catch {
      setRows(null);
      setStatus("error");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiBase, filter, query]);

  useEffect(() => {
    void load();
  }, [load]);

  // --- create -------------------------------------------------------------
  const [createOpen, setCreateOpen] = useState(false);
  const [draft, setDraft] = useState({ customer_name: "", customer_phone: "", device_label: "", fault: "" });
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState("");
  const draftValid =
    draft.customer_name.trim().length > 0 &&
    draft.customer_phone.trim().length >= 3 &&
    draft.device_label.trim().length > 0;

  const openCreate = () => {
    setDraft({ customer_name: "", customer_phone: "", device_label: "", fault: "" });
    setCreateError("");
    setCreateOpen(true);
  };

  const submitCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draftValid || createBusy) return;
    setCreateBusy(true);
    setCreateError("");
    try {
      await api.create({
        customer_name: draft.customer_name.trim(),
        customer_phone: draft.customer_phone.trim(),
        device_label: draft.device_label.trim(),
        fault: draft.fault.trim(),
      });
      setCreateOpen(false);
      await load();
    } catch (err) {
      setCreateError(err instanceof Error && err.message ? err.message : t("تعذر إنشاء الطلب"));
    } finally {
      setCreateBusy(false);
    }
  };

  // --- change step --------------------------------------------------------
  const [stepTarget, setStepTarget] = useState<MaintenanceRequest | null>(null);
  const [stepValue, setStepValue] = useState(0);
  const [publicNote, setPublicNote] = useState("");
  const [internalNote, setInternalNote] = useState("");
  const [stepBusy, setStepBusy] = useState(false);
  const [stepError, setStepError] = useState("");

  const openStep = (row: MaintenanceRequest) => {
    setStepTarget(row);
    setStepValue(row.step);
    setPublicNote(row.public_note ?? "");
    setInternalNote(row.internal_note ?? "");
    setStepError("");
  };

  const submitStep = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!stepTarget || stepBusy) return;
    setStepBusy(true);
    setStepError("");
    setSavingId(stepTarget.id);
    try {
      const out = await api.setStep(stepTarget.id, {
        step: stepValue,
        public_note: publicNote.trim() || null,
        internal_note: internalNote.trim() || null,
      });
      setRows((prev) => (prev ?? []).map((r) => (r.id === out.item.id ? out.item : r)));
      setStepTarget(null);
    } catch (err) {
      setStepError(err instanceof Error && err.message ? err.message : t("تعذر حفظ المرحلة"));
    } finally {
      setStepBusy(false);
      setSavingId(null);
    }
  };

  // --- cancel -------------------------------------------------------------
  const [cancelTarget, setCancelTarget] = useState<MaintenanceRequest | null>(null);
  const [cancelBusy, setCancelBusy] = useState(false);
  const [cancelError, setCancelError] = useState("");

  const submitCancel = async () => {
    if (!cancelTarget || cancelBusy) return;
    setCancelBusy(true);
    setCancelError("");
    setSavingId(cancelTarget.id);
    try {
      const out = await api.cancel(cancelTarget.id);
      setRows((prev) => (prev ?? []).map((r) => (r.id === out.item.id ? out.item : r)));
      setCancelTarget(null);
    } catch (err) {
      setCancelError(err instanceof Error && err.message ? err.message : t("تعذر إلغاء الطلب"));
    } finally {
      setCancelBusy(false);
      setSavingId(null);
    }
  };

  const ladder = steps.length ? steps : Object.keys(STEP_LABELS).filter((k) => k !== "cancelled");
  const chipFilters: { value: string; label: string }[] = [
    { value: "all", label: t("الكل") },
    ...ladder.map((key, index) => ({ value: String(index), label: t(STEP_CHIPS[key] ?? key) })),
    { value: "cancelled", label: t(STEP_CHIPS.cancelled) },
  ];

  return (
    <section aria-label={t("الصيانة")} className="website-maint flex flex-col gap-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-lg font-semibold">{t("الصيانة")}</h2>
          <p className="text-muted-foreground text-sm">
            {t("تتبع أجهزة العملاء. كل طلب ليه كود تتبع بيدخله العميل مع رقمه في الموقع.")}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button type="button" size="sm" onClick={openCreate}>
            <Plus data-icon="inline-start" />
            {inLang("طلب جديد", "New request")}
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => void load()}
            disabled={status === "loading"}
          >
            <RefreshCw data-icon="inline-start" />
            {t("تحديث")}
          </Button>
        </div>
      </div>

      <div className="website-maint-chips" role="group" aria-label={t("فلتر المرحلة")}>
        {chipFilters.map((chip) => (
          <button
            key={chip.value}
            type="button"
            className="website-maint-chip"
            aria-pressed={filter === chip.value}
            onClick={() => setFilter(chip.value)}
          >
            {chip.label}
          </button>
        ))}
      </div>

      <div className="website-maint-search">
        <Input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={t("ابحث بالكود أو الرقم أو الجهاز")}
          aria-label={t("ابحث بالكود أو الرقم أو الجهاز")}
        />
      </div>

      <ListState
        status={status}
        isEmpty={status === "ready" && !rows?.length}
        onRetry={() => void load()}
        emptyTitle={t("لسه مفيش طلبات صيانة")}
        emptyDescription={t("أول ما تستلم جهاز، اعمل طلب من «طلب جديد» وهيظهر هنا بكود تتبع.")}
      >
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("الكود")}</TableHead>
              <TableHead>{t("العميل")}</TableHead>
              <TableHead>{t("الجهاز")}</TableHead>
              <TableHead>{t("المرحلة")}</TableHead>
              <TableHead>{t("آخر تحديث")}</TableHead>
              <TableHead className="text-end">{t("إجراءات")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {(rows ?? []).map((row) => {
              const key = currentKey(row);
              return (
                <TableRow key={row.id}>
                  <TableCell className="font-medium" dir="ltr">
                    {row.tracking_code}
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-col">
                      <span>{row.customer_name}</span>
                      <span className="text-muted-foreground text-sm" dir="ltr">
                        {row.customer_phone}
                      </span>
                    </div>
                  </TableCell>
                  <TableCell>{row.device_label}</TableCell>
                  <TableCell>
                    <Badge variant={badgeVariant(key)}>{stepLabel(key)}</Badge>
                  </TableCell>
                  <TableCell>{updatedLabel(row.updated_at ?? row.created_at)}</TableCell>
                  <TableCell className="text-end">
                    {row.cancelled ? (
                      <span className="text-muted-foreground text-sm">—</span>
                    ) : (
                      <div className="flex items-center justify-end gap-2">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={savingId === row.id}
                          onClick={() => openStep(row)}
                          aria-label={tf("تغيير مرحلة {code}", { code: row.tracking_code })}
                        >
                          {t("تغيير المرحلة")}
                        </Button>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={savingId === row.id}
                          onClick={() => {
                            setCancelTarget(row);
                            setCancelError("");
                          }}
                          aria-label={tf("إلغاء الطلب {code}", { code: row.tracking_code })}
                        >
                          {t("إلغاء الطلب")}
                        </Button>
                      </div>
                    )}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </ListState>

      {/* Create ------------------------------------------------------------ */}
      <Dialog open={createOpen} onOpenChange={(open) => !open && setCreateOpen(false)}>
        <DialogContent dir={dir} className="text-start sm:max-w-md">
          <form onSubmit={submitCreate} className="flex flex-col gap-4">
            <DialogHeader>
              <DialogTitle>{t("طلب صيانة جديد")}</DialogTitle>
            </DialogHeader>
            <div className="flex flex-col gap-3">
              <label className="flex flex-col gap-1.5 text-sm" htmlFor="maint-name">
                <span>{t("اسم العميل")}</span>
                <Input
                  id="maint-name"
                  value={draft.customer_name}
                  onChange={(e) => setDraft((d) => ({ ...d, customer_name: e.target.value }))}
                  autoComplete="off"
                />
              </label>
              <label className="flex flex-col gap-1.5 text-sm" htmlFor="maint-phone">
                <span>{t("رقم التليفون")}</span>
                <Input
                  id="maint-phone"
                  dir="ltr"
                  inputMode="tel"
                  value={draft.customer_phone}
                  onChange={(e) => setDraft((d) => ({ ...d, customer_phone: e.target.value }))}
                  autoComplete="off"
                />
              </label>
              <label className="flex flex-col gap-1.5 text-sm" htmlFor="maint-device">
                <span>{t("الجهاز")}</span>
                <Input
                  id="maint-device"
                  value={draft.device_label}
                  onChange={(e) => setDraft((d) => ({ ...d, device_label: e.target.value }))}
                  placeholder={t("مثال: HP EliteBook 840")}
                  autoComplete="off"
                />
              </label>
              <label className="flex flex-col gap-1.5 text-sm" htmlFor="maint-fault">
                <span>{t("العطل")}</span>
                <Textarea
                  id="maint-fault"
                  rows={3}
                  value={draft.fault}
                  onChange={(e) => setDraft((d) => ({ ...d, fault: e.target.value }))}
                />
              </label>
              <p className="text-muted-foreground text-xs">
                {t("هيتعمل كود تتبع بلحاله بعد الإنشاء (مثال: MNT-7K3Q9X2M).")}
              </p>
              {createError && (
                <p role="alert" className="text-destructive-ink text-sm">
                  {createError}
                </p>
              )}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                {t("إلغاء")}
              </Button>
              <Button type="submit" disabled={!draftValid || createBusy}>
                {t(createBusy ? "جارٍ الإنشاء..." : "إنشاء الطلب")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Change step ------------------------------------------------------- */}
      <Dialog open={!!stepTarget} onOpenChange={(open) => !open && setStepTarget(null)}>
        <DialogContent dir={dir} className="text-start sm:max-w-md">
          <form onSubmit={submitStep} className="flex flex-col gap-4">
            <DialogHeader>
              <DialogTitle>{t("تغيير مرحلة الطلب")}</DialogTitle>
              <DialogDescription dir="ltr" className="text-start">
                {stepTarget ? `${stepTarget.tracking_code} · ${stepTarget.device_label}` : ""}
              </DialogDescription>
            </DialogHeader>
            <div className="flex flex-col gap-4">
              <div className="flex flex-col gap-2">
                <div className="website-maint-current text-sm">
                  <span className="text-muted-foreground">{t("المرحلة الحالية:")} </span>
                  <span className="font-medium">{stepLabel(stepTarget ? currentKey(stepTarget) : "")}</span>
                </div>
                <div
                  className="website-maint-ladder"
                  role="progressbar"
                  aria-label={t("المرحلة الحالية")}
                  aria-valuemin={1}
                  aria-valuemax={ladder.length}
                  aria-valuenow={(stepTarget?.step ?? 0) + 1}
                >
                  {ladder.map((key, index) => (
                    <span
                      key={key}
                      className="website-maint-seg"
                      data-done={index <= (stepTarget?.step ?? 0) ? "true" : "false"}
                    />
                  ))}
                </div>
              </div>
              <fieldset className="flex flex-col gap-2">
                <legend className="mb-1 text-sm font-medium">{t("المرحلة الجديدة")}</legend>
                {ladder.map((key, index) => (
                  <label key={key} className="website-maint-choice" data-selected={stepValue === index ? "true" : "false"}>
                    <input
                      type="radio"
                      name="maint-step"
                      value={index}
                      checked={stepValue === index}
                      onChange={() => setStepValue(index)}
                    />
                    <span>{stepLabel(key)}</span>
                  </label>
                ))}
              </fieldset>
              <label className="flex flex-col gap-1.5 text-sm" htmlFor="maint-public-note">
                <span>{t("ملاحظة للعميل (اختياري)")}</span>
                <Textarea
                  id="maint-public-note"
                  rows={2}
                  value={publicNote}
                  onChange={(e) => setPublicNote(e.target.value)}
                  placeholder={t("مثال: القطعة هتوصل يوم الأحد")}
                />
              </label>
              <label className="flex flex-col gap-1.5 text-sm" htmlFor="maint-internal-note">
                <span>{t("ملاحظة داخلية (لا تظهر للعميل)")}</span>
                <Textarea
                  id="maint-internal-note"
                  rows={2}
                  value={internalNote}
                  onChange={(e) => setInternalNote(e.target.value)}
                />
              </label>
              {stepError && (
                <p role="alert" className="text-destructive-ink text-sm">
                  {stepError}
                </p>
              )}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setStepTarget(null)}>
                {t("إلغاء")}
              </Button>
              <Button type="submit" disabled={stepBusy}>
                {t(stepBusy ? "جارٍ الحفظ..." : "حفظ المرحلة")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Cancel ------------------------------------------------------------ */}
      <Dialog open={!!cancelTarget} onOpenChange={(open) => !open && setCancelTarget(null)}>
        <DialogContent dir={dir} className="text-start sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>{t("إلغاء طلب الصيانة؟")}</DialogTitle>
            <DialogDescription dir="ltr" className="text-start">
              {cancelTarget ? `${cancelTarget.tracking_code} · ${cancelTarget.device_label}` : ""}
            </DialogDescription>
          </DialogHeader>
          <p className="text-sm">{t("الطلب هيفضل في القايمة كـ«ملغي»، ومش هيتشال. مفيش حذف.")}</p>
          {cancelError && (
            <p role="alert" className="text-destructive-ink text-sm">
              {cancelError}
            </p>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setCancelTarget(null)}>
              {t("رجوع")}
            </Button>
            <Button type="button" variant="destructive" disabled={cancelBusy} onClick={() => void submitCancel()}>
              {t(cancelBusy ? "جارٍ الإلغاء..." : "أيوه، الغِ الطلب")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}
