/**
 * Website tab maintenance section: the merchant surface for repair tickets.
 * The records are website-side (G11): a device that arrived by phone or in person is
 * booked here with the fields the activity adds (a serial or IMEI, what came with it, ...),
 * moved through the workspace's repair ticket stages (ERP-GAPS G3: the standard ladder or the
 * activity's own, as renamed in Settings › Stages) and cancelled when it is wrong -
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
import { CustomFieldInput } from "@app/framework/forms";
import { MASK, optionLabel, optionValue, type FieldDef } from "@app/lib/workspace";
import { getUILang, useUILang } from "@app/platform/site/studio/uiStrings";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/kit/table";
import { createSiteMaintenanceClient, type MaintenanceRequest } from "./siteMaintenance";
import type { OrderStage, StageHistory } from "./siteOrders";
import { stageLabel } from "./stageNames";
import { historyStart } from "./WebsiteOrders";
import "./websiteStrings";

// The standard ladder's words (app/platform/site/render.py TRACK_STEP_LABELS, ar), which are the
// site's standard repair ticket stages' names.
const STEP_LABELS: Record<string, string> = {
  received: "تم الاستلام",
  diagnosis: "الفحص والتشخيص",
  waiting_parts: "بانتظار قطع غيار",
  repairing: "جارٍ الإصلاح",
  ready: "جاهز للاستلام",
  delivered: "تم التسليم",
  cancelled: "ملغي",
};

// Filter chips carry the short form so all eight fit on one row (mockup), for a standard stage
// the workspace didn't rename.
const STEP_CHIPS: Record<string, string> = {
  received: "تم الاستلام",
  diagnosis: "الفحص",
  waiting_parts: "بانتظار قطع",
  repairing: "جار الإصلاح",
  ready: "جاهز",
  delivered: "تم التسليم",
  cancelled: "ملغي",
};

type BadgeTone = "secondary" | "outline" | "warning" | "info" | "success" | "destructive";
const STEP_BADGE: Record<string, BadgeTone> = {
  received: "secondary",
  diagnosis: "outline",
  waiting_parts: "warning",
  repairing: "info",
  ready: "success",
  delivered: "secondary",
  cancelled: "destructive",
};
// Another set's stages by their kind.
const KIND_BADGE: Record<OrderStage["kind"], BadgeTone> = {
  open: "secondary",
  active: "info",
  waiting: "warning",
  done: "success",
  cancelled: "destructive",
};

function badgeVariant(stages: OrderStage[], key: string): BadgeTone {
  const kind = stages.find((s) => s.id === key)?.kind;
  return STEP_BADGE[key] ?? (kind ? KIND_BADGE[kind] : "secondary");
}

/** A field's label on this screen. */
function fieldLabel(field: FieldDef, lang: "ar" | "en"): string {
  return (lang === "en" && field.label_en) || field.label || field.key;
}

/** What a request's fields hold, for its row: the values the team may see, by their labels. */
function extraSummary(fields: FieldDef[], extra: Record<string, unknown> | undefined, lang: "ar" | "en"): string {
  if (!extra) return "";
  return fields
    .filter((f) => !f.sensitive && !f.hidden)
    .map((f) => {
      const value = extra[f.key];
      if (value === undefined || value === null || value === "" || value === MASK) return "";
      const named = (v: unknown) => {
        const o = (f.options ?? []).find((x) => optionValue(x) === v);
        return o ? optionLabel(o, lang) : String(v);
      };
      const text = Array.isArray(value) ? value.map(named).join(lang === "en" ? ", " : "، ") : typeof value === "boolean" ? (value ? "✓" : "✗") : named(value);
      return text ? `${fieldLabel(f, lang)}: ${text}` : "";
    })
    .filter(Boolean)
    .join(" · ");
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
  return row.stage ?? row.step_key;
}

/** The standard stages when an answer carries none (a server before stages). */
const STANDARD: OrderStage[] = [...Object.keys(STEP_LABELS)].map((id) => ({
  id,
  name: STEP_LABELS[id],
  name_en: null,
  kind: id === "received" ? "open" : id === "waiting_parts" ? "waiting" : id === "delivered" ? "done" : id === "cancelled" ? "cancelled" : "active",
  hidden: false,
}));

export default function WebsiteMaintenance({ apiBase }: { apiBase: string }) {
  const lang = useUILang();
  const dir = lang === "en" ? "ltr" : "rtl";
  const [rows, setRows] = useState<MaintenanceRequest[] | null>(null);
  // The workspace's repair ticket stages and fields, from the list's answer.
  const [stages, setStages] = useState<OrderStage[]>(STANDARD);
  const [fields, setFields] = useState<FieldDef[]>([]);
  const [labelFrom, setLabelFrom] = useState<string[]>([]);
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
      const out = await api.list({ stage: filter, search: query });
      setRows(out.items);
      setStages(out.stages?.length ? out.stages : STANDARD);
      setFields((out.fields ?? []).filter((f) => !f.hidden));
      setLabelFrom(out.label_from ?? []);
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
  const [extra, setExtra] = useState<Record<string, unknown>>({});
  // The clerk types the device once: while «الجهاز» is left as it is, it is the brand and model
  // typed under «بيانات الجهاز» (the activity names them); typing in it makes it the clerk's.
  const [deviceOwn, setDeviceOwn] = useState(false);
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState("");
  const editable = fields.filter((f) => !f.readonly && f.type !== "reference" && f.type !== "structured");
  const builtFrom = labelFrom.map((k) => editable.find((f) => f.key === k)).filter((f): f is FieldDef => !!f);
  const builtLine = builtFrom
    .map((f) => (typeof extra[f.key] === "string" ? (extra[f.key] as string).trim() : ""))
    .filter(Boolean)
    .join(" ");
  const deviceLine = builtFrom.length && !deviceOwn ? builtLine : draft.device_label;
  const deviceField = (
    <div className="flex flex-col gap-1.5 text-sm">
      <label htmlFor="maint-device">{t("الجهاز")}</label>
      <Input
        id="maint-device"
        value={deviceLine}
        onChange={(e) => {
          const typed = e.target.value;
          setDraft((d) => ({ ...d, device_label: typed }));
          // Emptied, it follows the brand and model again.
          setDeviceOwn(typed.trim() !== "");
        }}
        placeholder={builtFrom.length ? builtFrom.map((f) => fieldLabel(f, lang)).join(" + ") : t("مثال: HP EliteBook 840")}
        aria-describedby={builtFrom.length ? "maint-device-hint" : undefined}
        autoComplete="off"
      />
      {builtFrom.length > 0 && (
        <span id="maint-device-hint" className="text-muted-foreground text-xs">
          {tf("بيتكتب لوحده من {fields}، وتقدر تعدّله.", {
            fields: builtFrom.map((f) => (lang === "en" ? `“${fieldLabel(f, lang)}”` : `«${fieldLabel(f, lang)}»`)).join(lang === "en" ? " and " : " و"),
          })}
        </span>
      )}
    </div>
  );
  const faultField = (
    <label className="flex flex-col gap-1.5 text-sm" htmlFor="maint-fault">
      <span>{t("العطل")}</span>
      <Textarea
        id="maint-fault"
        rows={3}
        value={draft.fault}
        onChange={(e) => setDraft((d) => ({ ...d, fault: e.target.value }))}
      />
    </label>
  );
  const extraMissing = editable.some((f) => f.required && [undefined, null, ""].includes(extra[f.key] as string)
    || (f.required && Array.isArray(extra[f.key]) && !(extra[f.key] as unknown[]).length));
  const draftValid =
    draft.customer_name.trim().length > 0 &&
    draft.customer_phone.trim().length >= 3 &&
    deviceLine.trim().length > 0 &&
    !extraMissing;

  const openCreate = () => {
    setDraft({ customer_name: "", customer_phone: "", device_label: "", fault: "" });
    setExtra({});
    setDeviceOwn(false);
    setCreateError("");
    setCreateOpen(true);
  };

  const submitCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draftValid || createBusy) return;
    setCreateBusy(true);
    setCreateError("");
    try {
      const values = Object.fromEntries(Object.entries(extra).filter(([, v]) =>
        v !== "" && v !== undefined && v !== null && !(Array.isArray(v) && !v.length)));
      await api.create({
        customer_name: draft.customer_name.trim(),
        customer_phone: draft.customer_phone.trim(),
        device_label: deviceLine.trim(),
        fault: draft.fault.trim(),
        ...(Object.keys(values).length ? { extra: values } : {}),
      });
      setCreateOpen(false);
      await load();
    } catch (err) {
      setCreateError(err instanceof Error && err.message ? err.message : t("تعذر إنشاء التذكرة"));
    } finally {
      setCreateBusy(false);
    }
  };

  // --- change stage -------------------------------------------------------
  const [stepTarget, setStepTarget] = useState<MaintenanceRequest | null>(null);
  const [stepValue, setStepValue] = useState("");
  const [publicNote, setPublicNote] = useState("");
  const [internalNote, setInternalNote] = useState("");
  const [stepBusy, setStepBusy] = useState(false);
  const [stepError, setStepError] = useState("");
  const [history, setHistory] = useState<StageHistory | "loading" | "error">("loading");

  const openStep = (row: MaintenanceRequest) => {
    setStepTarget(row);
    setStepValue(currentKey(row));
    setPublicNote(row.public_note ?? "");
    setInternalNote(row.internal_note ?? "");
    setStepError("");
    setHistory("loading");
    api.history(row.id).then((out) => setHistory(out), () => setHistory("error"));
  };

  const submitStep = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!stepTarget || stepBusy) return;
    setStepBusy(true);
    setStepError("");
    setSavingId(stepTarget.id);
    try {
      const out = await api.setStage(stepTarget.id, {
        stage: stepValue,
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
  const [cancelReason, setCancelReason] = useState("");
  const [cancelBusy, setCancelBusy] = useState(false);
  const [cancelError, setCancelError] = useState("");

  const submitCancel = async () => {
    if (!cancelTarget || cancelBusy) return;
    setCancelBusy(true);
    setCancelError("");
    setSavingId(cancelTarget.id);
    try {
      const out = await api.cancel(cancelTarget.id, cancelReason.trim() || null);
      setRows((prev) => (prev ?? []).map((r) => (r.id === out.item.id ? out.item : r)));
      setCancelTarget(null);
    } catch (err) {
      setCancelError(err instanceof Error && err.message ? err.message : t("تعذر إلغاء التذكرة"));
    } finally {
      setCancelBusy(false);
      setSavingId(null);
    }
  };

  // A stage without its own English (the standard ladder before the answer arrives) reads the catalogue's.
  const name = (id: string) => {
    const label = stageLabel(stages, id, lang);
    return lang === "en" ? t(label) : label;
  };
  // A ticket older than the stage history (v167) has no moves from before it (sf7): the dialog says
  // where it is and when the history starts, never that it hasn't moved.
  const moves = typeof history === "object" ? history.items : null;
  const startsOn = typeof history === "object" && history.older ? historyStart(history.since, lang, history.time_zone) : "";
  const visible = stages.filter((s) => !s.hidden);
  // The ladder: the visible stages a request moves through (a cancel is its own action).
  const ladder = visible.filter((s) => s.kind !== "cancelled");
  // A standard stage the workspace didn't rename keeps the mockup's short chip.
  const chipLabel = (s: OrderStage) =>
    lang !== "en" && STEP_CHIPS[s.id] && s.name === STEP_LABELS[s.id] ? STEP_CHIPS[s.id] : name(s.id);
  const chipFilters: { value: string; label: string }[] = [
    { value: "all", label: t("الكل") },
    ...visible.map((s) => ({ value: s.id, label: chipLabel(s) })),
  ];
  const at = stepTarget ? ladder.findIndex((s) => s.id === currentKey(stepTarget)) : -1;
  const movable = (row: MaintenanceRequest, id: string) =>
    id === currentKey(row) || !row.moves || row.moves.some((m) => m.id === id && m.how !== "cancel");
  const goesBack = !!stepTarget?.moves?.some((m) => m.id === stepValue && m.how === "back");
  const canCancel = (row: MaintenanceRequest) =>
    !row.cancelled && (!row.moves || row.moves.some((m) => m.how === "cancel"));

  return (
    <section aria-label={t("تذاكر الصيانة")} className="website-maint flex flex-col gap-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-lg font-semibold">{t("تذاكر الصيانة")}</h2>
          <p className="text-muted-foreground text-sm">
            {t("أجهزة العملاء اللي بتتصلّح عندك. كل تذكرة ليها كود تتبع بيدخله العميل مع رقمه في الموقع.")}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button type="button" size="sm" onClick={openCreate}>
            <Plus data-icon="inline-start" />
            {t("تذكرة جديدة")}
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
        emptyTitle={t("لسه مفيش تذاكر صيانة")}
        emptyDescription={t("أول ما تستلم جهاز، اعمل تذكرة من «تذكرة جديدة» وهتظهر هنا بكود تتبع.")}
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
                  <TableCell className="min-w-48 max-w-sm whitespace-normal">
                    <div className="flex flex-col">
                      <span>{row.device_label}</span>
                      {extraSummary(fields, row.extra, lang) && (
                        <span
                          className="text-muted-foreground line-clamp-2 text-xs"
                          dir="auto"
                          title={extraSummary(fields, row.extra, lang)}
                        >
                          {extraSummary(fields, row.extra, lang)}
                        </span>
                      )}
                    </div>
                  </TableCell>
                  <TableCell>
                    <Badge variant={badgeVariant(stages, key)}>{name(key)}</Badge>
                  </TableCell>
                  <TableCell>{updatedLabel(row.updated_at ?? row.created_at)}</TableCell>
                  <TableCell className="text-end">
                    {row.cancelled || (!row.moves?.length && row.moves !== undefined) ? (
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
                        {canCancel(row) && (
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={savingId === row.id}
                            onClick={() => {
                              setCancelTarget(row);
                              setCancelReason("");
                              setCancelError("");
                            }}
                            aria-label={tf("إلغاء التذكرة {code}", { code: row.tracking_code })}
                          >
                            {t("إلغاء التذكرة")}
                          </Button>
                        )}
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
        <DialogContent dir={dir} className={`text-start ${editable.length ? "max-h-[90vh] overflow-y-auto sm:max-w-xl" : "sm:max-w-md"}`}>
          <form onSubmit={submitCreate} className="flex flex-col gap-4">
            <DialogHeader>
              <DialogTitle>{t("تذكرة صيانة جديدة")}</DialogTitle>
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
              {builtFrom.length === 0 && deviceField}
              {builtFrom.length === 0 && faultField}
              {editable.length > 0 && (
                <fieldset className="flex flex-col gap-3 rounded-lg border border-border/70 p-3">
                  <legend className="px-1 text-xs font-bold text-muted-foreground">{t("بيانات الجهاز")}</legend>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    {editable.map((f) => (
                      <div
                        key={f.key}
                        className={f.type === "long_text" || f.type === "multi_choice" ? "sm:col-span-2" : undefined}
                      >
                        <label htmlFor={`maint-x-${f.key}`} className="mb-1.5 block text-sm">
                          {fieldLabel(f, lang)}
                          {f.required && " *"}
                        </label>
                        <CustomFieldInput
                          id={`maint-x-${f.key}`}
                          field={{ ...f, label: fieldLabel(f, lang), builtin: false, locked: false }}
                          value={extra[f.key]}
                          onChange={(v) => setExtra((x) => ({ ...x, [f.key]: v }))}
                        />
                      </div>
                    ))}
                  </div>
                </fieldset>
              )}
              {builtFrom.length > 0 && deviceField}
              {builtFrom.length > 0 && faultField}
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
                {t(createBusy ? "جارٍ الإنشاء..." : "إنشاء التذكرة")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Change step ------------------------------------------------------- */}
      <Dialog open={!!stepTarget} onOpenChange={(open) => !open && setStepTarget(null)}>
        <DialogContent dir={dir} className="max-h-[90vh] overflow-y-auto text-start sm:max-w-md">
          <form onSubmit={submitStep} className="flex flex-col gap-4">
            <DialogHeader>
              <DialogTitle>{t("تغيير مرحلة التذكرة")}</DialogTitle>
              <DialogDescription dir="ltr" className="text-start">
                {stepTarget ? `${stepTarget.tracking_code} · ${stepTarget.device_label}` : ""}
              </DialogDescription>
            </DialogHeader>
            <div className="flex flex-col gap-4">
              <div className="flex flex-col gap-2">
                <div className="website-maint-current text-sm">
                  <span className="text-muted-foreground">{t("المرحلة الحالية:")} </span>
                  <span className="font-medium">{stepTarget ? name(currentKey(stepTarget)) : ""}</span>
                </div>
                <div
                  className="website-maint-ladder"
                  role="progressbar"
                  aria-label={t("المرحلة الحالية")}
                  aria-valuemin={1}
                  aria-valuemax={ladder.length}
                  aria-valuenow={at + 1}
                >
                  {ladder.map((s, index) => (
                    <span
                      key={s.id}
                      className="website-maint-seg"
                      data-done={index <= at ? "true" : "false"}
                    />
                  ))}
                </div>
              </div>
              <fieldset className="flex flex-col gap-2">
                <legend className="mb-1 text-sm font-medium">{t("المرحلة الجديدة")}</legend>
                {ladder.map((s) => (
                  <label key={s.id} className="website-maint-choice" data-selected={stepValue === s.id ? "true" : "false"}>
                    <input
                      type="radio"
                      name="maint-step"
                      value={s.id}
                      checked={stepValue === s.id}
                      disabled={!stepTarget || !movable(stepTarget, s.id)}
                      onChange={() => setStepValue(s.id)}
                    />
                    <span>{name(s.id)}</span>
                  </label>
                ))}
              </fieldset>
              {goesBack && (
                <p className="text-sm text-warning-ink">
                  {t("الرجوع مرحلة لازم معاه ملاحظة جديدة: اكتب السبب في ملاحظة للعميل أو ملاحظة داخلية.")}
                </p>
              )}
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
              <div className="flex flex-col gap-1 text-sm">
                <h3 className="m-0 text-xs font-semibold text-muted-foreground">{t("سجل المراحل")}</h3>
                {history === "loading" && <p className="m-0 text-muted-foreground">{t("بنجيب السجل…")}</p>}
                {history === "error" && <p className="m-0 text-muted-foreground">{t("مقدرناش نجيب السجل.")}</p>}
                {moves && !moves.length && (startsOn ? (
                  <p className="m-0 flex flex-col gap-0.5">
                    <span className="font-medium">{t("دلوقتي:")} <bdi>{stepTarget && name(currentKey(stepTarget))}</bdi></span>
                    <span className="text-xs text-muted-foreground">{tf("سجل المراحل بيبدأ من {date}", { date: startsOn })}</span>
                  </p>
                ) : <p className="m-0 text-muted-foreground">{t("مفيش تحركات متسجلة لسه")}</p>)}
                {moves && moves.length > 0 && (
                  <ol aria-label={t("سجل المراحل")} className="m-0 flex list-none flex-col gap-2 p-0">
                    {moves.map((h, n) => (
                      <li key={n} className="flex flex-col gap-0.5 border-s-2 border-border ps-3">
                        <span className="font-medium" dir={lang === "en" ? "ltr" : "rtl"}>
                          {h.from && <><bdi>{name(h.from)}</bdi>{lang === "en" ? " → " : " ← "}</>}
                          <bdi>{name(h.to)}</bdi>
                        </span>
                        {h.internal_note && <span dir="auto">{h.internal_note}</span>}
                        {h.public_note && <span dir="auto">{tf("اتقال للعميل: {note}", { note: h.public_note })}</span>}
                        <span className="text-xs text-muted-foreground">
                          {[h.user_name, h.at ? updatedLabel(h.at) : null].filter(Boolean).join(" · ")}
                        </span>
                      </li>
                    ))}
                  </ol>
                )}
                {moves && moves.length > 0 && startsOn && (
                  <p className="m-0 mt-1 text-xs text-muted-foreground">{tf("سجل المراحل بيبدأ من {date}", { date: startsOn })}</p>
                )}
              </div>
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
            <DialogTitle>{t("إلغاء تذكرة الصيانة؟")}</DialogTitle>
            <DialogDescription dir="ltr" className="text-start">
              {cancelTarget ? `${cancelTarget.tracking_code} · ${cancelTarget.device_label}` : ""}
            </DialogDescription>
          </DialogHeader>
          <p className="text-sm">{t("التذكرة هتفضل في القايمة كـ«ملغي»، ومش هتتشال. مفيش حذف.")}</p>
          <label className="flex flex-col gap-1.5 text-sm" htmlFor="maint-cancel-reason">
            <span>{t("سبب الإلغاء (اختياري)")}</span>
            <Textarea
              id="maint-cancel-reason"
              rows={2}
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
            />
          </label>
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
              {t(cancelBusy ? "جارٍ الإلغاء..." : "أيوه، الغِ التذكرة")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}
