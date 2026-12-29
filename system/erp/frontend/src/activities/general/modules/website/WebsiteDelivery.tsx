/**
 * Website tab «التوصيل» (ADR-020 P2-D4): the delivery zones the checkout offers with their fees,
 * and pickup at the shop. The checkout prices every order on the server from these rows; a site
 * with no active zone and pickup off tells the customer that delivery is agreed with the shop.
 */
import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Pencil, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Input } from "@/components/kit/input";
import { Badge } from "@/components/kit/badge";
import { AmountInput } from "@app/components/AmountInput";
import { amountProblem } from "@app/lib/amount";
import { ListState } from "@/components/app/shared";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { SiteApiError } from "@app/platform/site/studio/sitePages";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { LIVE, listStatus } from "./api";
import { inLang } from "./websiteStrings";
import {
  EMPTY_ZONE, createDeliveryClient, daysText, feeText, summaryText, zoneDraft, zoneProblem,
  type CountryProfile, type DeliveryView, type Pickup, type ZoneDraft,
} from "@app/platform/site/simple/deliveryModel";

const DELIVERY = ["website", "delivery"];

export default function WebsiteDelivery({ apiBase }: { apiBase: string }) {
  const lang = useUILang();
  const en = lang === "en";
  const client = useMemo(() => createDeliveryClient({ baseUrl: apiBase }), [apiBase]);
  const qc = useQueryClient();
  const query = useQuery({ queryKey: DELIVERY, queryFn: () => client.get(), ...LIVE });
  const view = query.data;
  const [editing, setEditing] = useState<{ id: string | null; draft: ZoneDraft } | null>(null);
  // The owner's unsaved changes to pickup, over what is saved.
  const [pickupDraft, setPickup] = useState<Pickup | null>(null);
  const pickup = pickupDraft ?? view?.pickup;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // The workspace's country profile (E1-03): a zone can be one of its governorates.
  const country: CountryProfile | undefined = useQuery({ queryKey: ["settings", "country"], queryFn: () => client.country() }).data;
  const regionName = (id: string | null | undefined) => country?.regions.find((r) => r.id === id)?.[lang];
  const pickRegion = (draft: ZoneDraft, id: string): ZoneDraft => {
    const r = country?.regions.find((x) => x.id === id);
    const was = country?.regions.find((x) => x.id === draft.region);
    // A name comes from the governorate only when the owner hasn't written one: empty, or still
    // the previous governorate's own name. «داخل السويس» stays «داخل السويس» (sf7 trial).
    const fill = (name: string, before: string | undefined, next: string) =>
      !name.trim() || (before !== undefined && name === before) ? next : name;
    return r ? { ...draft, region: r.id, name: fill(draft.name, was?.ar, r.ar), name_en: fill(draft.name_en, was?.en, r.en) }
      : { ...draft, region: "" };
  };

  async function run(task: () => Promise<DeliveryView>) {
    setBusy(true); setError("");
    try { const v = await task(); qc.setQueryData(DELIVERY, v); setPickup(null); return true; }
    catch (e) { setError(e instanceof SiteApiError && e.detail ? e.detail : t("ما اتحفظش. جرّب تاني.")); return false; }
    finally { setBusy(false); }
  }
  if (query.isError && !view) {
    return (
      <section aria-label={t("التوصيل")}>
        <ListState status={listStatus(query)} isEmpty={false} onRetry={() => void query.refetch()} emptyTitle="" emptyDescription="">{null}</ListState>
      </section>
    );
  }
  if (!view || !pickup) return <section aria-label={t("التوصيل")}><p role="status" className="text-sm text-muted-foreground">{t("بنحمّل التوصيل…")}</p></section>;
  const problem = editing ? zoneProblem(editing.draft) : null;
  const saidByItsBox = !!editing && !!(amountProblem(editing.draft.fee) || amountProblem(editing.draft.free_above, { positive: true }));
  const move = (i: number, by: -1 | 1) => {
    const ids = view.zones.map((z) => z.id); const j = i + by;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    void run(() => client.orderZones(ids));
  };
  const pickupDirty = pickup.enabled !== view.pickup.enabled || (pickup.address ?? "") !== (view.pickup.address ?? "")
    || (pickup.address_en ?? "") !== (view.pickup.address_en ?? "");

  return (
    <section aria-labelledby="website-delivery-title" className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h2 id="website-delivery-title" className="sr-only">{t("التوصيل")}</h2>
          <p className="m-0 text-sm text-muted-foreground">{summaryText(view)}</p>
        </div>
        {!editing && <Button type="button" variant="outline" onClick={() => setEditing({ id: null, draft: EMPTY_ZONE })}><Plus data-icon="inline-start" /> {t("منطقة توصيل")}</Button>}
      </div>
      {view.zones.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("المنطقة")}</TableHead>
              <TableHead className="hidden sm:table-cell">{t("المصاريف")}</TableHead>
              <TableHead className="hidden sm:table-cell">{t("الحالة")}</TableHead>
              <TableHead className="text-end">{t("تعديل")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {view.zones.map((z, i) => {
              // In English the zone's English name leads and its Arabic one (the `name` field) follows.
              const shown = (en && z.name_en) || z.name;
              return (
              <TableRow key={z.id}>
                <TableCell className="whitespace-normal">
                  {en && z.name_en
                    ? <><span className="font-medium me-2">{z.name_en}</span><span className="text-xs text-muted-foreground" lang="ar" dir="rtl">{z.name}</span></>
                    : <><span className="font-medium me-2" lang={en ? "ar" : undefined}>{z.name}</span>{z.name_en && <span className="text-xs text-muted-foreground" dir="ltr">{z.name_en}</span>}</>}
                  {regionName(z.region) && <span className="block text-xs text-muted-foreground">{tf("محافظة {region}", { region: regionName(z.region) ?? "" })}</span>}
                  {/* On a phone the fee and the state are read here: the area's buttons stay in view. */}
                  <span className="mt-1 block sm:hidden">{feeText(z)}{!z.active && <Badge variant="secondary" className="ms-2">{inLang("مقفولة", "Off")}</Badge>}</span>
                  <span className="block text-xs text-muted-foreground sm:hidden">{daysText(z.days_min, z.days_max, lang)}</span></TableCell>
                <TableCell className="hidden sm:table-cell">{feeText(z)}{daysText(z.days_min, z.days_max, lang) && <span className="block text-xs text-muted-foreground">{daysText(z.days_min, z.days_max, lang)}</span>}</TableCell>
                <TableCell className="hidden sm:table-cell"><Badge variant={z.active ? "default" : "secondary"}>{z.active ? t("شغّالة") : inLang("مقفولة", "Off")}</Badge></TableCell>
                <TableCell className="text-end">
                  <div className="inline-grid grid-cols-2 items-center gap-1 sm:inline-flex">
                    <Button type="button" size="sm" variant="ghost" aria-label={tf("«{zone}» لفوق", { zone: shown })} disabled={busy || i === 0} onClick={() => move(i, -1)}><ArrowUp /></Button>
                    <Button type="button" size="sm" variant="ghost" aria-label={tf("«{zone}» لتحت", { zone: shown })} disabled={busy || i === view.zones.length - 1} onClick={() => move(i, 1)}><ArrowDown /></Button>
                    <Button type="button" size="sm" variant="ghost" aria-label={tf("عدّل «{zone}»", { zone: shown })} onClick={() => setEditing({ id: z.id, draft: zoneDraft(z) })}><Pencil /></Button>
                    <Button type="button" size="sm" variant="ghost" aria-label={tf("امسح «{zone}»", { zone: shown })} disabled={busy} onClick={() => void run(() => client.deleteZone(z.id))}><Trash2 /></Button>
                  </div>
                </TableCell>
              </TableRow>
              );
            })}
          </TableBody>
        </Table>
      )}
      {editing && (
        <form className="grid gap-3 rounded-lg border border-border bg-card p-3 sm:grid-cols-2"
              onSubmit={(e) => { e.preventDefault(); if (!problem) void run(() => editing.id ? client.updateZone(editing.id, editing.draft) : client.addZone(editing.draft)).then((ok) => ok && setEditing(null)); }}>
          {country && country.regions.length > 0 && (
            <label className="flex flex-col gap-1 text-sm sm:col-span-2">{country.regions_label[lang]}
              <select className="h-8 w-full rounded-lg border border-input bg-transparent px-2.5 text-sm" value={editing.draft.region ?? ""}
                      onChange={(e) => setEditing({ ...editing, draft: pickRegion(editing.draft, e.target.value) })}>
                <option value="">{t("منطقة من عندك")}</option>
                {country.regions.map((r) => <option key={r.id} value={r.id}>{r[lang]}</option>)}
              </select></label>
          )}
          <label className="flex flex-col gap-1 text-sm">{t("اسم المنطقة")}
            <Input value={editing.draft.name} maxLength={128} onChange={(e) => setEditing({ ...editing, draft: { ...editing.draft, name: e.target.value } })} /></label>
          <label className="flex flex-col gap-1 text-sm">{t("الاسم بالإنجليزي (اختياري)")}
            <Input dir="ltr" value={editing.draft.name_en} maxLength={128} onChange={(e) => setEditing({ ...editing, draft: { ...editing.draft, name_en: e.target.value } })} /></label>
          <div className="flex flex-col gap-1 text-sm"><label htmlFor="zone-fee">{t("مصاريف التوصيل (ج.م)")}</label>
            <AmountInput id="zone-fee" dir="ltr" value={editing.draft.fee} onChange={(fee) => setEditing({ ...editing, draft: { ...editing.draft, fee } })} /></div>
          <div className="flex flex-col gap-1 text-sm"><label htmlFor="zone-free">{t("مجاني من (اختياري)")}</label>
            <AmountInput id="zone-free" dir="ltr" positive value={editing.draft.free_above} onChange={(free_above) => setEditing({ ...editing, draft: { ...editing.draft, free_above } })} /></div>
          <label className="flex flex-col gap-1 text-sm">{t("بيوصل في (أقل عدد أيام، اختياري)")}
            <Input dir="ltr" inputMode="numeric" value={editing.draft.days_min ?? ""} onChange={(e) => setEditing({ ...editing, draft: { ...editing.draft, days_min: e.target.value } })} /></label>
          <label className="flex flex-col gap-1 text-sm">{t("لحد (أكتر عدد أيام، اختياري)")}
            <Input dir="ltr" inputMode="numeric" value={editing.draft.days_max ?? ""} onChange={(e) => setEditing({ ...editing, draft: { ...editing.draft, days_max: e.target.value } })} /></label>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={editing.draft.active} onChange={(e) => setEditing({ ...editing, draft: { ...editing.draft, active: e.target.checked } })} />
            {t("شغّالة (بتظهر للعميل وهو بيطلب)")}</label>
          <div className="flex gap-2 sm:col-span-2">
            <Button type="submit" disabled={busy || !!problem}>{t("حفظ المنطقة")}</Button>
            <Button type="button" variant="ghost" onClick={() => setEditing(null)}>{t("إلغاء")}</Button>
          </div>
          {problem && !saidByItsBox && <p role={editing.draft.name ? "alert" : undefined} className={`m-0 text-sm sm:col-span-2 ${editing.draft.name ? "text-destructive" : "text-muted-foreground"}`}>{problem}</p>}
        </form>
      )}
      <fieldset className="flex flex-col gap-2 rounded-lg border border-border p-3">
        <legend className="px-1 text-sm font-semibold">{t("الاستلام من المحل")}</legend>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={pickup.enabled} onChange={(e) => setPickup({ ...pickup, enabled: e.target.checked })} />
          {t("العميل يقدر يستلم من المحل من غير مصاريف توصيل")}</label>
        {pickup.enabled && (
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="flex flex-col gap-1 text-sm">{t("عنوان المحل")}
              <Input value={pickup.address ?? ""} maxLength={300} onChange={(e) => setPickup({ ...pickup, address: e.target.value })} /></label>
            <label className="flex flex-col gap-1 text-sm">{t("العنوان بالإنجليزي (اختياري)")}
              <Input dir="ltr" value={pickup.address_en ?? ""} maxLength={300} onChange={(e) => setPickup({ ...pickup, address_en: e.target.value })} /></label>
          </div>
        )}
        {pickupDirty && <Button type="button" className="self-start" disabled={busy || (pickup.enabled && !(pickup.address ?? "").trim())} onClick={() => void run(() => client.putPickup(pickup))}>{t("حفظ الاستلام")}</Button>}
      </fieldset>
      {error && <p role="alert" className="m-0 rounded-lg bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
    </section>
  );
}
