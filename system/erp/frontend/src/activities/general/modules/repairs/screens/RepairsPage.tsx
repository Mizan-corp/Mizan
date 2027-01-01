/**
 * Repair tickets: the bench's list (the repairs module; a shop needs no website for it).
 * A device that came to the counter is booked here with the fields the activity adds (a serial or
 * IMEI, what came with it, …), moved through the workspace's stages (Settings › Stages) and
 * cancelled when it is wrong; nothing is deleted. A ticket opens on its own page (TicketPage).
 * If the shop has a site with a tracking page, the customer follows the ticket there by its code.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Plus, ReceiptText, RefreshCw } from "lucide-react";
import { ListFilters, ListRow, ListRows, ResponsiveList, RowMenu } from "@/components/app/list";
import { ListState, SearchField } from "@/components/app/shared";
import { Badge } from "@/components/kit/badge";
import { Button } from "@/components/kit/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/kit/dialog";
import { Card } from "@/components/kit/card";
import { DropdownMenuGroup, DropdownMenuItem } from "@/components/kit/dropdown-menu";
import { Input } from "@/components/kit/input";
import { Textarea } from "@/components/kit/textarea";
import { Select } from "@/components/ui";
import Choices from "@app/components/Choices";
import { CustomFieldInput } from "@app/framework/forms";
import { useAuth } from "@/stores/auth";
import type { Stage } from "@app/framework/stages";
import { type FieldDef } from "@app/lib/workspace";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/kit/table";
import { cn } from "@/lib/utils";
import { callableNumber, type PhoneRule } from "@app/lib/phone";
import { useStudioWords } from "@app/lib/studioWords";
import { SampleTag } from "@app/components/SampleTag";
import { useIsSample } from "@app/lib/samples";
import { useTenantNav } from "@app/lib/tenant";
import { useFeature } from "@app/lib/nav";
import { type Branch, createRepairsClient, type EarlierRepair, type Elsewhere, type OpenIn, type Ticket } from "../api";
import CancelDialog from "../components/CancelDialog";
import { NameInput, PhoneInput } from "../components/CustomerFields";
import { BookingBranch } from "../components/Branches";
import { ForCustomerDialog } from "../components/ForCustomer";
import { KeptUntil } from "../components/Private";
import { CameFrom, EarlierRepairs } from "../components/Returns";
import ReceiptSettingsDialog from "../components/ReceiptSettingsDialog";
import StageDialog from "../components/StageDialog";
import { badgeVariant, canCancel, canChange, currentKey, extraSummary, fieldLabel, OPEN_IN, PRICE_STATE, priceText, STANDARD, STEP_CHIPS, STEP_LABELS, ticketStageName, TOUCH, updatedLabel } from "../ticketView";
import "../repairs.css";
import "../repairsStrings";

const API_BASE: string = (import.meta.env.VITE_API_URL as string | undefined) ?? "/api";

/** A filter that isn't a stage: handed over without the invoice of their agreed price. A stage's id has no colon. */
const UNBILLED = "is:unbilled";
/** Those that came back under their warranty: one more. */
const RETURNED = "is:returned";

/** The customer hasn't said yes to the price: a yes is what everyone expects, the rest asks for someone. */
const unsettled = (row: Ticket): boolean => !!row.price && row.price.state !== "approved" && canChange(row);

export default function RepairsPage() {
  // Booking, moving and cancelling need repairs:manage; repairs:view reads.
  const can = useAuth((s) => s.can);
  const manage = can("repairs:manage");
  // Who may make the invoice looks for the tickets that went without theirs.
  const bills = useFeature("repairs.parts_invoice") && can("repairs:bill");
  const { tenantTo } = useTenantNav();
  const isSample = useIsSample("repair_tickets");
  const navigate = useNavigate();
  useStudioWords();
  const lang = useUILang();
  const dir = lang === "en" ? "ltr" : "rtl";
  const [rows, setRows] = useState<Ticket[] | null>(null);
  // The workspace's repair ticket stages and fields, from the list's answer.
  const [stages, setStages] = useState<Stage[]>(STANDARD);
  const [fields, setFields] = useState<FieldDef[]>([]);
  const [labelFrom, setLabelFrom] = useState<string[]>([]);
  const [phoneRule, setPhoneRule] = useState<PhoneRule | null>(null);
  const [status, setStatus] = useState<"loading" | "error" | "ready">("loading");
  // Until the list has answered once, nobody knows which fields a device is booked with: none is booked without them.
  const [known, setKnown] = useState(false);
  // The filter is in the address: a stage, or where the open tickets are (the home's cards open the list on one).
  const [address, setAddress] = useSearchParams();
  const now = address.get("now") as OpenIn | null, card = now && now in OPEN_IN ? now : undefined;
  const filter = card ? `now:${card}` : address.get("stage") ?? "all";
  const branch = address.get("branch") ?? "";
  const [branches, setBranches] = useState<Branch[]>([]);
  const [elsewhere, setElsewhere] = useState<Elsewhere | null>(null);
  const [anyReturned, setAnyReturned] = useState(false);
  const show = (value: string, where: string) => setAddress({
    ...(value === "all" ? {} : value.startsWith("now:") ? { now: value.slice(4) } : { stage: value }), ...(where ? { branch: where } : {}),
  }, { replace: true });
  const setFilter = (value: string) => show(value, branch);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const api = useMemo(() => createRepairsClient({ baseUrl: API_BASE }), []);

  // Typing reloads once the box settles, not on every keystroke.
  useEffect(() => {
    const timer = setTimeout(() => setQuery(search.trim()), 250);
    return () => clearTimeout(timer);
  }, [search]);

  const load = useCallback(async () => {
    setStatus("loading");
    try {
      const out = await api.list({ ...(card ? { now: card } : filter === UNBILLED ? { unbilled: true } : filter === RETURNED ? { returned: true } : { stage: filter }), ...(branch ? { branch } : {}), search: query });
      setBranches(out.branches ?? []);
      setElsewhere(out.elsewhere ?? null);
      setAnyReturned(!!out.any_returned);
      setRows(out.items);
      setStages(out.stages?.length ? out.stages : STANDARD);
      setFields((out.fields ?? []).filter((f) => !f.hidden));
      setLabelFrom(out.label_from ?? []);
      setPhoneRule(out.phone ?? null);
      setKnown(true);
      setStatus("ready");
    } catch {
      setRows(null);
      setStatus("error");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, filter, branch, query]);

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
  // Their answer to being messaged about the device; null while they haven't been asked.
  const [messagesOk, setMessagesOk] = useState<boolean | null>(null);
  const [takenIn, setTakenIn] = useState("");
  // The ticket this device was handed over on before, when it came back.
  const [before, setBefore] = useState<EarlierRepair | null>(null);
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
        className="pointer-coarse:h-11"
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
  const draftValid = known &&
    draft.customer_name.trim().length > 0 &&
    (phoneRule ? !!callableNumber(draft.customer_phone, phoneRule) : draft.customer_phone.trim() !== "") &&
    deviceLine.trim().length > 0 &&
    !extraMissing;

  const openCreate = () => {
    setDraft({ customer_name: "", customer_phone: "", device_label: "", fault: "" });
    setExtra({});
    setDeviceOwn(false);
    setMessagesOk(null);
    setTakenIn("");
    setBefore(null);
    setCreateError("");
    setCreateOpen(true);
  };
  /** The device of an earlier ticket again: its customer and the device's own details are filled in, over nothing that was typed. The
   * fault, what came with it and the rest belong to the day it came in, and are asked again. */
  const cameBack = async (id: string) => {
    try {
      const { item, device_fields = [], handed_over_on } = await api.get(id);
      const device = Object.fromEntries(device_fields.filter((k) => item.extra?.[k] != null).map((k) => [k, item.extra![k]]));
      setDraft((d) => ({ ...d, customer_name: d.customer_name.trim() ? d.customer_name : item.customer_name,
        customer_phone: d.customer_phone.trim() ? d.customer_phone : item.customer_phone, device_label: item.device_label }));
      setDeviceOwn(true);
      setExtra((x) => ({ ...x, ...device }));
      setBefore({ id, tracking_code: item.tracking_code, device_label: item.device_label, warranty: item.warranty, handed_over_on: handed_over_on ?? item.updated_at ?? "" });
    } catch {
      setCreateError(t("مقدرناش نجيب بيانات الجهاز من تذكرته اللي فاتت. اكتبها هنا."));
    }
  };

  // The home's «استلم جهاز» opens the new ticket. The address lets go of it, so a reload or Back doesn't open it again.
  // So does «الجهاز رجع» on a ticket's page, with that ticket's customer and device.
  const again = address.get("again");
  const asked = address.has("new") || !!again;
  useEffect(() => {
    if (!asked) return;
    setAddress({}, { replace: true });
    if (!manage) return;
    openCreate();
    if (again) void cameBack(again);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asked]);

  const submitCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draftValid || createBusy) return;
    setCreateBusy(true);
    setCreateError("");
    try {
      const values = Object.fromEntries(Object.entries(extra).filter(([, v]) =>
        v !== "" && v !== undefined && v !== null && !(Array.isArray(v) && !v.length)));
      const out = await api.create({
        customer_name: draft.customer_name.trim(),
        customer_phone: draft.customer_phone.trim(),
        device_label: deviceLine.trim(),
        fault: draft.fault.trim(),
        ...(Object.keys(values).length ? { extra: values } : {}),
        ...(messagesOk === null ? {} : { messages_ok: messagesOk }),
        ...(branches.length && takenIn ? { warehouse_id: takenIn } : {}),
        ...(before ? { returned_from: before.id } : {}),
      });
      setCreateOpen(false);
      setTell({ ticket: out.item, title: t("اتسجلت التذكرة") });
      await load();
    } catch (err) {
      setCreateError(err instanceof Error && err.message ? err.message : t("تعذر إنشاء التذكرة"));
    } finally {
      setCreateBusy(false);
    }
  };

  const [stageTarget, setStageTarget] = useState<Ticket | null>(null);
  const [cancelTarget, setCancelTarget] = useState<Ticket | null>(null);
  const [receiptOpen, setReceiptOpen] = useState(false);
  // What to tell the customer, and why now: the ticket was booked, or got to a stage they wait for.
  const [tell, setTell] = useState<{ ticket: Ticket; title: string } | null>(null);
  const saved = (ticket: Ticket) => {
    const moved = rows?.find((r) => r.id === ticket.id)?.stage !== ticket.stage;
    if (moved && stages.find((s) => s.id === ticket.stage)?.notify) setTell({ ticket, title: t("بلّغ العميل") });
    setRows((prev) => (prev ?? []).map((r) => (r.id === ticket.id ? ticket : r)));
  };

  const name = (id: string) => ticketStageName(stages, id, lang);
  // A standard stage the workspace didn't rename keeps the short chip.
  const chipLabel = (s: Stage) =>
    lang !== "en" && STEP_CHIPS[s.id] && s.name === STEP_LABELS[s.id] ? STEP_CHIPS[s.id] : name(s.id);
  const chipFilters: { value: string; label: string }[] = [
    { value: "all", label: t("الكل") },
    ...(card ? [{ value: filter, label: t(OPEN_IN[card]) }] : []),
    ...stages.filter((s) => !s.hidden || s.in_use).map((s) => ({ value: s.id, label: chipLabel(s) })),
    ...(bills ? [{ value: UNBILLED, label: t("من غير فاتورة") }] : []),
    ...(anyReturned || filter === RETURNED ? [{ value: RETURNED, label: t("رجعت في الضمان") }] : []),
  ];

  const narrowed = filter !== "all" || !!branch || !!query;

  return (
    <section dir={dir} aria-label={t("تذاكر الصيانة")} className="flex flex-col gap-3 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 md:items-start">
        <div className="flex flex-col gap-1">
          <h1 className="text-lg font-semibold max-md:text-2xl">{t("تذاكر الصيانة")}</h1>
          <p className="text-muted-foreground text-sm max-md:hidden">
            {t("أجهزة العملاء اللي بتتصلّح عندك. كل تذكرة ليها كود، ولو عندك موقع العميل يتابع جهازه بيه.")}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="md:hidden">
            <RowMenu label={t("المزيد")}>
              <DropdownMenuGroup>
                {can("settings") && <DropdownMenuItem onClick={() => setReceiptOpen(true)}><ReceiptText /> {t("إيصال الاستلام")}</DropdownMenuItem>}
                <DropdownMenuItem onClick={() => void load()}><RefreshCw /> {t("تحديث")}</DropdownMenuItem>
              </DropdownMenuGroup>
            </RowMenu>
          </div>
          {manage && (
            <Button type="button" className={TOUCH} onClick={openCreate}>
              <Plus data-icon="inline-start" />
              {t("تذكرة جديدة")}
            </Button>
          )}
          {can("settings") && (
            <Button type="button" variant="outline" className={cn(TOUCH, "max-md:hidden")} onClick={() => setReceiptOpen(true)}>
              <ReceiptText data-icon="inline-start" />
              {t("إيصال الاستلام")}
            </Button>
          )}
          <Button type="button" variant="ghost" className={cn(TOUCH, "max-md:hidden")} onClick={() => void load()} disabled={status === "loading"}>
            <RefreshCw data-icon="inline-start" />
            {t("تحديث")}
          </Button>
        </div>
      </div>

      {/* On a phone the stages would push the tickets off the screen: they wait behind the filter button. */}
      <ListFilters active={(filter === "all" ? 0 : 1) + (branch ? 1 : 0)} search={
        <SearchField value={search} onChange={setSearch} placeholder={t("ابحث بالكود أو الرقم أو الجهاز")} label={t("ابحث بالكود أو الرقم أو الجهاز")} />
      }>
        <Select className="col-span-2 h-11 md:hidden" aria-label={t("فلتر المرحلة")} value={filter} onChange={(e) => setFilter(e.target.value)}>
          {chipFilters.map((chip) => <option key={chip.value} value={chip.value}>{chip.value === "all" ? t("كل المراحل") : chip.label}</option>)}
        </Select>
        <div className="hidden md:block">
          <Choices label={t("فلتر المرحلة")} picked={filter} onPick={(value) => value !== null && setFilter(value)}
            options={chipFilters.map((chip) => ({ id: chip.value, name: chip.label }))} />
        </div>
        {branches.length > 0 && (
          <Select className="col-span-2 h-11 md:h-9 md:w-auto" aria-label={t("فلتر الفرع")} value={branch} onChange={(e) => show(filter, e.target.value)}>
            <option value="">{t("كل الفروع")}</option>
            {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </Select>
        )}
      </ListFilters>

      {elsewhere && status === "ready" && (
        <Card role="status" className="gap-1 p-4">
          <p className="m-0 font-medium">{tf("الجهاز ده في فرع تاني: {branch}", { branch: elsewhere.branch })}</p>
          <p className="m-0 text-sm text-muted-foreground"><bdi>{elsewhere.device_label}</bdi> · <bdi dir="ltr">{elsewhere.tracking_code}</bdi> · <bdi>{name(elsewhere.stage)}</bdi></p>
        </Card>
      )}
      {(!elsewhere || status !== "ready" || !!rows?.length) && <ListState
        status={status}
        isEmpty={status === "ready" && !rows?.length}
        onRetry={() => void load()}
        emptyTitle={t(filter === UNBILLED && !query ? "مفيش أجهزة اتسلّمت من غير فاتورة" : narrowed ? "مفيش تذاكر بالبحث ده" : "لسه مفيش تذاكر صيانة")}
        emptyDescription={t(filter === UNBILLED && !query ? "لما حد يسلّم جهاز العميل وافق على سعره من غير فاتورة، هتلاقيه هنا بالسبب ومين سلّمه."
          : narrowed ? "امسح البحث أو اختار «الكل»." : "أول ما تستلم جهاز، اعمل تذكرة من «تذكرة جديدة» وهتظهر هنا بكود تتبع.")}
      >
        <ResponsiveList tableFrom={900} table={<Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("الكود")}</TableHead>
              <TableHead>{t("العميل")}</TableHead>
              <TableHead>{t("الجهاز")}</TableHead>
              <TableHead>{t("المرحلة")}</TableHead>
              {branches.length > 0 && <TableHead>{t("الفرع")}</TableHead>}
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
                    <Link className="text-primary hover:underline" to={tenantTo(`/repairs/tickets/${row.id}`)}>{row.tracking_code}</Link>
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-col">
                      <span className="flex items-center gap-1.5">{row.customer_name}<SampleTag show={isSample(row.id)} /></span>
                      <span className="text-muted-foreground text-sm" dir="ltr">
                        {row.customer_phone}
                      </span>
                    </div>
                  </TableCell>
                  <TableCell className="min-w-44 max-w-sm whitespace-normal">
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
                    {row.price && (
                      <span className="mt-1 block whitespace-normal text-xs text-muted-foreground">
                        <bdi className="whitespace-nowrap">{priceText(row.price, lang)}</bdi> · {t(PRICE_STATE[row.price.state].label)}
                      </span>
                    )}
                    {row.unbilled && (
                      <span className="mt-1 block max-w-64 whitespace-normal text-xs text-warning-ink">
                        {tf("من غير فاتورة: {reason}", { reason: row.unbilled.reason })}{row.unbilled.by && <> · <bdi>{row.unbilled.by}</bdi></>}
                      </span>
                    )}
                  </TableCell>
                  {branches.length > 0 && <TableCell className="whitespace-normal">{row.branch ? <bdi>{row.branch.name}</bdi> : <span className="text-muted-foreground">{t("مش متسجل")}</span>}</TableCell>}
                  <TableCell className="whitespace-normal">{updatedLabel(row.updated_at ?? row.created_at)}</TableCell>
                  <TableCell className="text-end">
                    {!manage || !canChange(row) ? (
                      <span className="text-muted-foreground text-sm">—</span>
                    ) : (
                      <div className="flex items-center justify-end gap-2">
                        <Button
                          type="button"
                          variant="outline"
                          className={TOUCH}
                          onClick={() => setStageTarget(row)}
                          aria-label={tf("تغيير مرحلة {code}", { code: row.tracking_code })}
                        >
                          {t("تغيير المرحلة")}
                        </Button>
                        {canCancel(row) && (
                          <Button
                            type="button"
                            variant="outline"
                            className={TOUCH}
                              onClick={() => setCancelTarget(row)}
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
        </Table>}>
          <ListRows label={t("تذاكر الصيانة")}>
            {(rows ?? []).map((row) => (
              <ListRow key={row.id} title={row.device_label} openLabel={`${row.device_label} · ${row.customer_name} · ${row.tracking_code}`}
                onOpen={() => navigate(tenantTo(`/repairs/tickets/${row.id}`))}
                amount={row.price && <bdi>{priceText(row.price, lang)}</bdi>}
                details={[
                  isSample(row.id) && <SampleTag show />,
                  <bdi>{row.customer_name}</bdi>,
                  row.branch && <bdi>{row.branch.name}</bdi>,
                  row.price && unsettled(row)
                    && <span className={row.price.state === "declined" ? "text-destructive-ink" : undefined}>{t(PRICE_STATE[row.price.state].label)}</span>,
                  row.unbilled && <span className="text-warning-ink">{tf("من غير فاتورة: {reason}", { reason: row.unbilled.reason })}</span>,
                  // One of the two fits; search and the ticket have the code.
                  !unsettled(row) && !row.unbilled && !row.branch && <bdi dir="ltr">{row.tracking_code}</bdi>,
                ]}
                aside={name(currentKey(row))} />
            ))}
          </ListRows>
        </ResponsiveList>
      </ListState>}

      {/* Create ------------------------------------------------------------ */}
      <Dialog open={createOpen} onOpenChange={(open) => !open && setCreateOpen(false)}>
        <DialogContent dir={dir} className={`text-start ${editable.length ? "max-h-[90vh] overflow-y-auto sm:max-w-xl" : "sm:max-w-md"}`}>
          <form onSubmit={submitCreate} className="flex flex-col gap-4">
            <DialogHeader>
              <DialogTitle>{t("تذكرة صيانة جديدة")}</DialogTitle>
            </DialogHeader>
            <div className="flex flex-col gap-3">
              {before && <CameFrom before={before} onDrop={() => setBefore(null)} />}
              <NameInput value={draft.customer_name} onChange={(v) => setDraft((d) => ({ ...d, customer_name: v }))} />
              <PhoneInput value={draft.customer_phone} rule={phoneRule} onChange={(v) => setDraft((d) => ({ ...d, customer_phone: v }))} />
              {!before && createOpen && phoneRule && callableNumber(draft.customer_phone, phoneRule) && <EarlierRepairs phone={draft.customer_phone.trim()} api={api} onPick={(id) => void cameBack(id)} />}
              {branches.length > 0 && <BookingBranch value={takenIn} onChange={setTakenIn} />}
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span id="maint-messages">{t("يحب نبعتله أخبار جهازه على واتساب؟")}</span>
                <Choices labelledBy="maint-messages" picked={messagesOk === null ? null : messagesOk ? "yes" : "no"}
                  onPick={(answer) => setMessagesOk(answer === null ? null : answer === "yes")} options={[{ id: "yes", name: t("أيوه") }, { id: "no", name: t("لأ") }]} />
              </div>
              {builtFrom.length === 0 && deviceField}
              {builtFrom.length === 0 && faultField}
              {editable.length > 0 && (
                <fieldset className="flex flex-col gap-3 rounded-lg border border-border/70 p-3">
                  <legend className="px-1 text-xs font-bold text-muted-foreground">{t("بيانات الجهاز")}</legend>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 pointer-coarse:[&_input:not([type=checkbox],[type=radio])]:h-11 pointer-coarse:[&_select]:h-11">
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
                          describedBy={f.kept_until ? `maint-x-${f.key}-kept` : undefined}
                        />
                        {f.kept_until && <KeptUntil id={`maint-x-${f.key}-kept`} />}
                        {f.searchable && !before && typeof extra[f.key] === "string" && (extra[f.key] as string).trim().length > 3
                          && <div className="mt-2"><EarlierRepairs serial={(extra[f.key] as string).trim()} api={api} onPick={(id) => void cameBack(id)} /></div>}
                      </div>
                    ))}
                  </div>
                </fieldset>
              )}
              {!known && (status === "error" ? (
                <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/70 p-3 text-sm">
                  <span className="min-w-0 flex-1 basis-48 text-destructive-ink">{t("فيه خانات هنا مقدرناش نجيبها. جرّب تاني قبل ما تستلم الجهاز.")}</span>
                  <Button type="button" variant="outline" className="pointer-coarse:h-11" onClick={() => void load()}>{t("جرّب تاني")}</Button>
                </div>
              ) : <p role="status" className="m-0 text-sm text-muted-foreground">{t("بنجيب باقي الخانات...")}</p>)}
              {builtFrom.length > 0 && deviceField}
              {builtFrom.length > 0 && faultField}
              <p className="text-muted-foreground text-xs">
                {t("هيتعمل كود تتبع لوحده بعد الإنشاء (مثال: MNT-7K3Q9X2M).")}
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

      <StageDialog ticket={stageTarget} stages={stages} fields={fields} api={api} onSaved={saved} onClose={() => setStageTarget(null)}
        onInvoice={can("repairs:bill") ? (ticket) => navigate(tenantTo(`/repairs/tickets/${ticket.id}?invoice=1`)) : undefined} />
      <CancelDialog ticket={cancelTarget} stages={stages} fields={fields} api={api} onSaved={saved} onClose={() => setCancelTarget(null)}
        onInspection={(ticket, done) => navigate(tenantTo(`/repairs/tickets/${ticket.id}${done ? "" : "?invoice=inspection"}`))} />
      <ForCustomerDialog ticket={tell?.ticket ?? null} stages={stages} title={tell?.title ?? ""} api={api} onClose={() => setTell(null)} />
      <ReceiptSettingsDialog open={receiptOpen} api={api} onClose={() => setReceiptOpen(false)} />
    </section>
  );
}
