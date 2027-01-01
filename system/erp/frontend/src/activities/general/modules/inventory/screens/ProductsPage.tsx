/**
 * PAGE CONTRACT
 * Page: الأصناف (/products)
 * User: أمين مخزن أو مدير يدير الكتالوج (إضافة/تعديل/إيقاف صنف، باركودات، صورة، سجل الحركة)
 * Outcome: العثور على صنف وفتح بطاقته، أو إضافة صنف جديد
 * Primary information: الاسم، الكود، التصنيف، أسعار التجزئة/الجملة، الرصيد، حالة النشاط
 * Primary action (per state): populated → فتح بطاقة الصنف (الصف)؛ filtered-empty → «مسح البحث»؛ first-empty → «منتج جديد»؛ error → «إعادة المحاولة»
 * Secondary action: «صنف جديد» دائمًا في رأس الصفحة؛ عرض الأصناف الموقوفة
 * Required states: loading (skeleton), error (retry), filtered-empty (reset), first-use-empty, populated
 * Responsive: 1440 جدول كامل؛ 768 إخفاء الجملة/الشركة؛ 390 صورة صغيرة + الاسم كامل على سطرين + السعر تحته + «يظهر في الموقع» جنبه، والباقي في بطاقة الصنف
 */
import { useState } from "react";
import { BilingualField } from "@app/framework/BilingualField";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Barcode, FileSpreadsheet, ImageOff, ListChecks, Plus, Tags } from "lucide-react";
import { api, apiUrl } from "@/lib/api";
import { money, qty as fq } from "@/lib/format";
import { Button, Empty, ErrorBox, Modal, Select, Spinner, Input, useToast } from "@/components/ui";
import { cn } from "@/lib/utils";
import { ListFilters, ListRow, ListRows, PickMark, ResponsiveList } from "@/components/app/list";
import { Money, SearchField, TablePagination, TableShell } from "@/components/app/shared";
import { Badge as KitBadge } from "@/components/kit/badge";
import { Skeleton } from "@/components/kit/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { ExcelActions } from "@app/components/ExcelActions";
import { ImportDialog } from "@app/components/import/ImportDialog";
import { RecordFormFields, cleanExtra, missingRequired, useRecordForm, type ExtraValues } from "@app/framework/forms";
import { useVat, type TaxCode } from "@app/lib/vat";
import { useErpText } from "@app/lib/erpStrings";
import { readQuantity } from "@app/lib/quantity";
import { useWriteOnce } from "@app/lib/writeOnce";
import { useBranch } from "@app/components/AppShell";
import "@activities/general/modules/inventory/inventoryStrings";
import { type ProductRow, STOCK_KEYS, useCategories, useSubcategories } from "@activities/general/modules/inventory/api";
import { NO_QUANTITY, imageSrc, readAmount, productsText, subcategoriesOf } from "@activities/general/modules/inventory/lib";
import { LabelsDialog } from "@activities/general/modules/inventory/components/LabelsDialog";
import { InventoryHeader } from "@activities/general/modules/inventory/components/InventoryHeader";
import { Shortage } from "@activities/general/modules/inventory/components/Shortage";
import { ItsService } from "@activities/general/modules/inventory/components/ItsService";
import { ProductDetailModal } from "@activities/general/modules/inventory/components/ProductDetail";
import {
  BackorderSwitch, KindSelect, LeadDaysField, NeverCountSwitch, OpeningQtyField, ReorderPointField, leadDaysBody, leadDaysProblem, type ProductKind,
} from "@activities/general/modules/inventory/components/ProductSwitches";
import {
  BrandField, CatalogSettings, GalleryField, SpecsField, saveProductSpecs, specDraft, uploadExtraImage, useProductSpecs, useSpecs,
  type SpecDraft,
} from "@activities/general/modules/inventory/components/ProductCatalog";
import { AmountInput } from "@app/components/AmountInput";
import { ProductPictureField, uploadProductImage } from "@activities/general/modules/inventory/components/ProductPicture";
import { PUBLIC_ADDRESS_KEY, ProductAddressField } from "@activities/general/modules/inventory/components/ProductAddress";
import {
  ProductSiteSwitch, RowSiteSwitch, SITE_SWITCHES_KEY, SiteDisplayPanel, SiteSummary, putSiteDisplay, putSiteProducts, useSiteSwitches, useSiteText,
} from "@activities/general/modules/inventory/components/ProductSite";
import { SampleTag } from "@app/components/SampleTag";

interface Product extends ProductRow {
  size?: string | null; name_en?: string | null; description?: string | null; description_en?: string | null; extra?: ExtraValues; tax_code?: TaxCode;
  allow_backorder?: boolean;
  brand_id?: string | null; compare_at_price?: string | null; warranty?: string | null; warranty_en?: string | null;
  lead_days_min?: number | null; lead_days_max?: number | null;
}
type Status = "active" | "inactive";
const PAGE = 25;
const EMPTY_FORM = { name: "", name_en: "", slug: "", barcode: "", unit: "قطعة", kind: "stocked" as ProductKind, never_count: false, opening_qty: "", opening_warehouse_id: "", reorder_point: "", allow_backorder: false, retail_price: "", wholesale_price: "", cost_price: "", category_id: "", subcategory_id: "", tax_code: "standard" as TaxCode, description: "", description_en: "", warranty: "", warranty_en: "", lead_days_min: "", lead_days_max: "", brand_id: "", compare_at_price: "" };

export default function ProductsPage() {
  const qc = useQueryClient();
  const { toast } = useToast();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<Status>("active");
  const [categoryId, setCategoryId] = useState("");
  const [page, setPage] = useState(1);
  // The profit notice opens the list on the products it says were sold without a cost.
  const [params, setParams] = useSearchParams();
  const soldNoCost = params.get("no_cost") || "";
  const showAll = () => { setParams((p) => { p.delete("no_cost"); return p; }, { replace: true }); setPage(1); };
  const [editing, setEditing] = useState<Partial<Product> | null>(null);
  // A product's own address, from a page that names it: «مين عمل إيه».
  const openId = params.get("open");
  const setOpenId = (id: string | null) => setParams((p) => { if (id) p.set("open", id); else p.delete("open"); return p; }, { replace: true });
  const [form, setForm] = useState(EMPTY_FORM);
  const [extra, setExtra] = useState<ExtraValues>({});
  const [picture, setPicture] = useState<File | null>(null);
  // What the product sells online with (ADR-020 P2-D1): specs and extra photos are sent once the
  // product exists, like the main picture.
  const specs = useSpecs();
  const [specsDraft, setSpecsDraft] = useState<SpecDraft>({});
  const [specsLoadedFor, setSpecsLoadedFor] = useState<string | null>(null);
  const [gallery, setGallery] = useState<File[]>([]);
  const [catalog, setCatalog] = useState(false);
  const savedSpecs = useProductSpecs(editing?.id);
  if (editing?.id && savedSpecs.data && specsLoadedFor !== editing.id) {
    setSpecsLoadedFor(editing.id);
    setSpecsDraft(specDraft(savedSpecs.data));
  }
  // «يظهر في الموقع»: shown only where the Simple Studio is on and the user may change the site.
  const site = useSiteSwitches();
  const siteState = site.data ?? null;
  const onSiteIds = new Set(siteState?.on_site ?? []);
  const [onSite, setOnSite] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  // A phone's list shows its ticks only after «اختيار» in the «…».
  const [picking, setPicking] = useState(false);
  const stopPicking = () => { setPicking(false); setSelected([]); };
  const [siteSettings, setSiteSettings] = useState(false);
  const [labels, setLabels] = useState(false);
  const [importing, setImporting] = useState(false);
  const { L } = useSiteText();
  const { locale, t, tf, en, named, lang } = useErpText();
  const layout = useRecordForm("product");
  const vat = useVat();
  const missing = missingRequired(layout.data, extra, locale);
  const daysProblem = leadDaysProblem(form.lead_days_min, form.lead_days_max);
  // A new product's first count, for goods the owner counts. Empty: not counted yet, which isn't zero.
  const { warehouses, branchId } = useBranch();
  const openingBranch = form.opening_warehouse_id || branchId || warehouses[0]?.id || "";
  const asksQty = !!editing && !editing.id && form.kind === "stocked" && !form.never_count && !!openingBranch;
  const opening = readQuantity(form.opening_qty, form.unit);
  const ofService = editing?.offering_id;
  const qtyProblem = asksQty && !!form.opening_qty.trim() && !opening;
  // The quantity in all branches that needs an order; empty is no point (0), and a product nobody counts has none.
  const counted = form.kind === "stocked" && !form.never_count;
  const reorderPoint = readQuantity(form.reorder_point, form.unit);
  const pointProblem = counted && !!form.reorder_point.trim() && !reorderPoint;
  // What is typed in the prices: Arabic or English digits. A price that can't be read stops the save.
  const price = (raw: string) => readAmount(raw, 2);
  const badPrices = ([["retail_price", "سعر التجزئة"], ["wholesale_price", "سعر الجملة"], ["cost_price", "التكلفة"], ["compare_at_price", "السعر قبل الخصم"]] as const)
    .filter(([k]) => form[k].trim() && !price(form[k]));
  // 0 is stored as "no price yet", and the sale refuses it (sales/services/checks.py).
  const noPrice = !!price(form.retail_price)?.isZero();
  const wholesaleOnly = noPrice && !!price(form.wholesale_price)?.gt(0);
  const noCost = asksQty && !!opening?.gt(0) && !price(form.cost_price)?.gt(0);
  // Once goods came in at a cost, theirs is the average the shop counts with, and a cost typed here leaves it alone.
  const average = Number(editing?.id && editing.avg_cost) || 0, typedCost = price(form.cost_price);
  const keepsAverage = average > 0 && !!typedCost?.gt(0) && !typedCost.eq(average);
  const noQuantity = (p: Product) => t(NO_QUANTITY[p.kind === "service" ? "service" : p.never_count ? "never_count" : "uncounted"]);
  /** Sold past zero: how much is missing. */
  const cats = useCategories();
  const subs = useSubcategories();
  const subName = new Map((subs.data ?? []).map((s) => [s.id, named(s.name, s.name_en)]));
  const catName = new Map((cats.data ?? []).map((c) => [c.id, named(c.name, c.name_en)]));

  const list = useQuery({
    queryKey: ["products", search, status, categoryId, page, soldNoCost],
    queryFn: () => api.get<{ items: Product[]; total: number; pages: number }>(
      `/products${soldNoCost && `?${soldNoCost.split(",").map((id) => `ids=${encodeURIComponent(id)}`).join("&")}`}`,
      { search: search || undefined, status, category_id: categoryId || undefined, page, page_size: PAGE },
    ),
  });

  function openNew() {
    setForm({ ...EMPTY_FORM, unit: t("قطعة") });
    setExtra({});
    setPicture(null);
    setSpecsDraft({});
    setSpecsLoadedFor(null);
    setGallery([]);
    setOnSite(false);
    save.reset();
    setEditing({});
  }
  function openEdit(p: Product) {
    setForm({
      name: p.name, name_en: p.name_en ?? "", slug: p.slug ?? "", barcode: p.barcode ?? "", unit: p.unit, description: p.description ?? "", description_en: p.description_en ?? "",
      retail_price: p.retail_price, wholesale_price: p.wholesale_price, kind: p.kind ?? "stocked", never_count: p.never_count === true,
      opening_qty: "", opening_warehouse_id: "", reorder_point: Number(p.reorder_point) > 0 ? String(Number(p.reorder_point)) : "",
      allow_backorder: p.allow_backorder === true,
      cost_price: Number(p.cost_price) > 0 ? p.cost_price! : "", category_id: p.category_id ?? "", subcategory_id: p.subcategory_id ?? "", tax_code: p.tax_code ?? "standard",
      brand_id: p.brand_id ?? "", compare_at_price: p.compare_at_price ?? "",
      warranty: p.warranty ?? "", warranty_en: p.warranty_en ?? "",
      lead_days_min: p.lead_days_min == null ? "" : String(p.lead_days_min),
      lead_days_max: p.lead_days_max == null ? "" : String(p.lead_days_max),
    });
    setExtra(p.extra ?? {});
    setPicture(null);
    setSpecsDraft({});
    setSpecsLoadedFor(null);
    setGallery([]);
    setOnSite(onSiteIds.has(p.id));
    save.reset();
    setEditing(p);
  }

  const save = useWriteOnce({
    mutationFn: async (_: void, once) => {
      const body: Record<string, unknown> = {
        name: form.name, name_en: form.name_en.trim() || null,
        // An edit always sends the address: "" clears it (the page goes back to the name's address).
        slug: editing?.id ? form.slug.trim() : form.slug.trim() || null, barcode: form.barcode || null, unit: form.unit,
        // Both languages' rich text (E1-06), sanitized by the server; "" clears one on an edit.
        description: form.description.trim() || (editing?.id ? "" : null),
        description_en: form.description_en.trim() || (editing?.id ? "" : null),
        // The product's own warranty line on its website page; "" clears it on an edit.
        warranty: form.warranty.trim() || (editing?.id ? "" : null),
        warranty_en: form.warranty_en.trim() || (editing?.id ? "" : null),
        retail_price: price(form.retail_price)?.toString(), wholesale_price: price(form.wholesale_price)?.toString() ?? "0", kind: form.kind, never_count: form.never_count,
        allow_backorder: form.allow_backorder,
        category_id: form.category_id || null,
        subcategory_id: form.subcategory_id || null, tax_code: form.tax_code,
        extra: cleanExtra(extra),
      };
      const cost = price(form.cost_price), before = price(form.compare_at_price);
      if (cost) body.cost_price = cost.toString();
      if (asksQty && opening) Object.assign(body, { opening_qty: opening.toString(), opening_warehouse_id: openingBranch });
      if (counted) body.reorder_point = reorderPoint?.toString() ?? "0";
      if (form.brand_id) body.brand_id = form.brand_id;
      else if (editing?.id) body.clear_brand = true;
      if (before?.gt(0)) body.compare_at_price = before.toString();
      else if (editing?.id) body.clear_compare_at = true;
      Object.assign(body, leadDaysBody(form.lead_days_min, form.lead_days_max, !!editing?.id));
      // The pair is always sent whole: clearing one clears the other, so a product can never keep a
      // subcategory that belongs to a category it is no longer filed under.
      if (editing?.id && !form.category_id) body.clear_category = true;
      if (editing?.id && !form.subcategory_id) body.clear_subcategory = true;
      const saved = editing?.id ? await api.put<Product>(`/products/${editing.id}`, body) : await once.post<Product>("/products", body);
      const id = editing?.id ?? saved.id;
      // The picture goes up once the product exists. A refused picture must not read as a
      // refused product: the product is saved either way, and the owner is told which part failed.
      let pictureError: string | null = null;
      if (picture) {
        try { await uploadProductImage(id, picture); } catch (e) { pictureError = (e as Error).message; }
      }
      // Specs and the extra photos of a new product, the same way: the product is saved either way.
      try {
        if ((specs.data ?? []).length && (editing?.id || Object.keys(specsDraft).length)) {
          await saveProductSpecs(id, specs.data ?? [], specsDraft);
        }
        for (const f of gallery) await uploadExtraImage(id, f);
      } catch (e) { pictureError = pictureError ?? (e as Error).message; }
      // The site switch is written once the product exists, and the same way: a refused switch
      // must not read as a refused product.
      let siteError: string | null = null;
      const wasOnSite = !!editing?.id && onSiteIds.has(editing.id);
      if (siteState && onSite !== wasOnSite) {
        try {
          const out = await putSiteProducts([{ product_id: id, on_site: onSite }]);
          if (out.dropped_inactive.includes(id)) siteError = L("الصنف موقوف", "the product is inactive");
        } catch (e) { siteError = (e as Error).message; }
      }
      return { id, pictureError, siteError, siteWanted: onSite };
    },
    // A refused address is shown under the field: ask again so the hint has the server's reason.
    onError: () => qc.invalidateQueries({ queryKey: [PUBLIC_ADDRESS_KEY] }),
    onSuccess: ({ id, pictureError, siteError, siteWanted }) => {
      if (pictureError) toast("error", tf("حُفظ الصنف، لكن الصورة لم تُرفع: {error}", { error: pictureError }));
      if (siteError) {
        toast("error", siteWanted
          ? L(`حُفظ الصنف، لكن لم يُعرض في الموقع: ${siteError}`, `The product was saved, but it was not put on the site: ${siteError}`)
          : L(`حُفظ الصنف، لكنه ما زال ظاهرًا في الموقع: ${siteError}`, `The product was saved, but it is still on the site: ${siteError}`));
      }
      if (!pictureError && !siteError) toast("success", editing?.id ? t("حُفظ الصنف") : t("أُضيف الصنف"));
      qc.invalidateQueries({ queryKey: SITE_SWITCHES_KEY });
      qc.invalidateQueries({ queryKey: ["product", id] });
      setEditing(null);
      setPicture(null);
      for (const k of STOCK_KEYS) qc.invalidateQueries({ queryKey: [k] });
    },
  });

  // Many products at once, from the list's ticks.
  const bulk = useMutation({
    mutationFn: (on: boolean) => putSiteProducts(selected.map((product_id) => ({ product_id, on_site: on }))),
    onSuccess: (out, on) => {
      const skipped = out.dropped_inactive.length;
      toast("success", on
        ? L(`اتعرض في الموقع: ${out.changed.length} صنف`, `Put on the site: ${out.changed.length} products`)
        : L(`اتشال من الموقع: ${out.changed.length} صنف`, `Taken off the site: ${out.changed.length} products`));
      if (skipped) toast("error", L(`${skipped} صنف موقوف ومش هيظهر في الموقع`, `${skipped} inactive products cannot show on the site`));
      stopPicking();
      qc.invalidateQueries({ queryKey: SITE_SWITCHES_KEY });
    },
    onError: (e) => toast("error", (e as Error).message),
  });
  const display = useMutation({
    mutationFn: ({ prices, images }: { prices: boolean; images: boolean }) => putSiteDisplay(prices, images),
    onSuccess: (out) => {
      qc.setQueryData(SITE_SWITCHES_KEY, out);
      toast("success", L("اتحفظ، وظاهر في الموقع على طول", "Saved, and live on the site"));
    },
    onError: (e) => {
      toast("error", (e as Error).message);
      qc.invalidateQueries({ queryKey: SITE_SWITCHES_KEY });
    },
  });
  // One product's own switch, right on its row.
  const rowSite = useMutation({
    mutationFn: ({ id, on }: { id: string; on: boolean }) => putSiteProducts([{ product_id: id, on_site: on }]),
    onSuccess: (out, { id, on }) => {
      if (out.dropped_inactive.includes(id)) toast("error", L("الصنف موقوف ومش هيظهر في الموقع", "This product is inactive and cannot show on the site"));
      else toast("success", on ? L("بقى ظاهر في الموقع", "Now on the site") : L("اتشال من الموقع", "Taken off the site"));
      qc.invalidateQueries({ queryKey: SITE_SWITCHES_KEY });
    },
    onError: (e) => toast("error", (e as Error).message),
  });
  // Ticks only make sense where the switches apply, and only for active products.
  const ticks = status === "active";
  const pageIds = (list.data?.items ?? []).map((p) => p.id);
  const allPicked = pageIds.length > 0 && pageIds.every((id) => selected.includes(id));
  const toggle = (id: string) => setSelected(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);

  const totalPages = list.data?.pages ?? 1;
  const total = list.data?.total ?? 0;
  const filtered = !!search || !!categoryId || !!soldNoCost;

  return (
    <div className="flex flex-col gap-6 max-md:gap-4">
      <InventoryHeader
        title={t("الأصناف")}
        subtitle={status === "active"
          ? productsText(total, "active", en)
          : L(`${total} صنف موقوف`, total === 1 ? "1 inactive product" : `${total} inactive products`)}
        actions={<>
          <ExcelActions list="products" params={{ search: search || undefined, status, category_id: categoryId || undefined, ids: soldNoCost ? soldNoCost.split(",") : undefined }} onImport={() => setImporting(true)}
                        more={[
                          { icon: Tags, label: L("الماركات والمواصفات", "Brands and specs"), run: () => setCatalog(true) },
                          ...(ticks && total ? [{ icon: ListChecks, label: L("اختيار", "Select"), run: () => setPicking(true), phoneOnly: true }] : []),
                        ]} />
          <Button className="max-md:h-11" onClick={openNew}><Plus size={16} /> {t("صنف جديد")}</Button>
        </>}
      />
      <ImportDialog open={importing} onClose={() => setImporting(false)} path="/products/import" entity="products"
                    noun={["الأصناف", "Products"]}
                    onImported={() => { qc.invalidateQueries({ queryKey: ["products"] }); qc.invalidateQueries({ queryKey: ["categories"] }); qc.invalidateQueries({ queryKey: ["subcategories"] }); }} />

      {siteState && <SiteSummary state={siteState} onOpen={() => setSiteSettings(true)} />}
      {siteState && (
        <Modal open={siteSettings} onClose={() => setSiteSettings(false)} title={L("إعدادات الموقع", "Site settings")}>
          <SiteDisplayPanel state={siteState} busy={display.isPending}
                            onDisplay={(prices, images) => display.mutate({ prices, images })} />
        </Modal>
      )}

      <ListFilters active={(categoryId ? 1 : 0) + (status === "active" ? 0 : 1)}
                   search={<SearchField value={search} onChange={(v) => { setSearch(v); setPage(1); }} placeholder={t("ابحث بالاسم أو الكود أو الباركود…")} />}>
        <Select className="max-md:h-11 md:w-44" value={categoryId} onChange={(e) => { setCategoryId(e.target.value); setPage(1); }} aria-label={t("التصنيف")}>
          <option value="">{t("كل التصنيفات")}</option>
          {(cats.data ?? []).map((c) => <option key={c.id} value={c.id} lang={lang(named(c.name, c.name_en))}>{named(c.name, c.name_en)}</option>)}
        </Select>
        <Select className="max-md:h-11 md:w-36" value={status} onChange={(e) => { setStatus(e.target.value as Status); setPage(1); stopPicking(); }} aria-label={t("الحالة")}>
          <option value="active">{t("النشطة")}</option>
          <option value="inactive">{t("الموقوفة")}</option>
        </Select>
      </ListFilters>

      {ticks && (selected.length > 0 || picking) && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary/40 bg-primary/10 px-4 py-2.5 text-xs shadow-sm max-md:sticky max-md:top-16 max-md:z-20 max-md:border-border max-md:bg-card max-md:text-sm max-md:[&_button]:min-h-11">
          <div className="flex items-center gap-2">
            <span className="font-bold text-primary">{productsText(selected.length, "selected", en)}</span>
            {picking && !allPicked && (
              <button type="button" onClick={() => setSelected(Array.from(new Set([...selected, ...pageIds])))} className="px-2 underline underline-offset-4 md:hidden">
                {L("اختيار الكل", "Select all")}
              </button>
            )}
            <button type="button" onClick={stopPicking} className="text-[11px] text-muted-foreground underline hover:text-foreground max-md:px-2 max-md:text-sm max-md:underline-offset-4">
              {L("إلغاء التحديد", "Clear selection")}
            </button>
          </div>
          <div className={cn("flex flex-wrap items-center gap-2", !selected.length && "hidden")}>
            <Button size="sm" variant="outline" onClick={() => setLabels(true)}>
              <Barcode className="size-4" /> {t("ملصقات الباركود")}
            </Button>
            {siteState && (
              <>
                <Button size="sm" disabled={bulk.isPending} onClick={() => bulk.mutate(true)}>{L("اعرضها في الموقع", "Put on the site")}</Button>
                <Button size="sm" variant="outline" disabled={bulk.isPending} onClick={() => bulk.mutate(false)}>{L("شيلها من الموقع", "Take off the site")}</Button>
              </>
            )}
          </div>
        </div>
      )}

      {soldNoCost && (
        <div role="status" className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/40 bg-amber-500/5 px-4 py-2.5 text-xs text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
          <span>{L("الأصناف دي اتباعت من غير تكلفة. افتح الصنف واكتب تكلفته.", "These products were sold with no cost written. Open each one and write its cost.")}</span>
          <button type="button" className="font-semibold text-primary underline" onClick={showAll}>{L("اعرض كل الأصناف", "Show all products")}</button>
        </div>
      )}

      {list.isLoading ? (
        <div className="flex flex-col gap-2" aria-busy="true">
          <Skeleton className="h-10 w-full" />
          {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
        </div>
      ) : list.isError ? (
        <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
      ) : !list.data!.items.length ? (
        <Empty
          text={filtered ? t("لا توجد نتائج") : status === "inactive" ? t("لا توجد أصناف موقوفة") : L("لسه مفيش أصناف", "No products yet")}
          hint={filtered ? t("لا يوجد صنف يطابق البحث أو التصنيف — امسح التصفية وحاول مجددًا.") : status === "inactive" ? undefined : L("ضيف أول صنف بنفسك، أو هات أصنافك كلها من ملف Excel.", "Add your first one, or bring them all from an Excel file.")}
          action={filtered ? (
            <Button variant="outline" onClick={() => { setSearch(""); setCategoryId(""); showAll(); }}>{t("مسح التصفية")}</Button>
          ) : status === "active" ? (
            <div className="flex flex-wrap justify-center gap-2">
              <Button onClick={openNew}><Plus size={16} /> {L("ضيف أول صنف", "Add your first product")}</Button>
              <Button variant="outline" onClick={() => setImporting(true)}><FileSpreadsheet size={16} /> {L("استيراد من Excel", "Import from Excel")}</Button>
            </div>
          ) : undefined}
        />
      ) : (
        <ResponsiveList tableFrom={700} table={
          <TableShell>
            <Table>
              <TableHeader>
                <TableRow>
                  {ticks && (
                    <TableHead className="w-10 text-center">
                      <input type="checkbox" aria-label={L("تحديد كل أصناف الصفحة", "Select every product on this page")}
                             checked={allPicked}
                             onChange={(e) => setSelected(e.target.checked
                               ? Array.from(new Set([...selected, ...pageIds]))
                               : selected.filter((id) => !pageIds.includes(id)))}
                             className="size-4 cursor-pointer rounded border-border accent-primary" />
                    </TableHead>
                  )}
                  <TableHead>{t("الكود")}</TableHead>
                  <TableHead>{t("الاسم")}</TableHead>
                  <TableHead className="hidden md:table-cell">{t("التصنيف")}</TableHead>
                  <TableHead className="text-end">{t("تجزئة")}</TableHead>
                  <TableHead className="text-end">{t("جملة")}</TableHead>
                  <TableHead className="hidden lg:table-cell text-end">{named("الرصيد", "Stock")}</TableHead>
                  <TableHead>{t("الحالة")}</TableHead>
                  {siteState && (
                    <TableHead className="whitespace-nowrap">{L("يظهر في الموقع", "On the site")}</TableHead>
                  )}
                </TableRow>
              </TableHeader>
              <TableBody>
                {list.data!.items.map((p) => { const name = named(p.name, p.name_en); return (
                  <TableRow key={p.id} className="cursor-pointer" onClick={() => setOpenId(p.id)}>
                    {ticks && (
                      <TableCell className="w-10 text-center" onClick={(e) => e.stopPropagation()}>
                        <input type="checkbox" aria-label={L(`تحديد ${p.name}`, `Select ${name}`)} checked={selected.includes(p.id)}
                               onChange={() => toggle(p.id)}
                               className="size-4 cursor-pointer rounded border-border accent-primary" />
                      </TableCell>
                    )}
                    <TableCell className="num text-xs text-muted-foreground" dir="ltr">{p.code ?? "—"}</TableCell>
                    {/* The whole name on up to two lines, never cut to a few letters. */}
                    <TableCell className="w-full max-w-0 whitespace-normal font-medium">
                      <div className="flex items-center gap-3">
                        <ProductThumb src={imageSrc(p.image_url, apiUrl)} />
                        <div className="min-w-0 flex-1">
                          <span className="line-clamp-2 break-words leading-snug" title={name} lang={lang(name)}>{name}</span>
                          <SampleTag show={p.is_demo} className="mt-0.5" />
                          <span className="mt-0.5 flex flex-wrap gap-x-2 text-xs text-muted-foreground lg:hidden">
                            {p.current_qty == null ? <span>{noQuantity(p)}</span>
                              : Number(p.current_qty) < 0 && <Shortage qty={p.current_qty} />}
                          </span>
                        </div>
                      </div>
                    </TableCell>
                    <TableCell className="hidden md:table-cell text-muted-foreground">{((cat) => <span lang={lang(cat)}>{cat}</span>)(
                      (p.subcategory_id && subName.get(p.subcategory_id)) ?? (p.category_id ? catName.get(p.category_id) : null) ?? "—")}</TableCell>
                    <TableCell className="num text-end font-semibold">{p.price_from && <span className="text-xs font-normal text-muted-foreground">{t("تبدأ من")} </span>}{money(p.retail_price)}</TableCell>
                    <TableCell className="num text-end">{money(p.wholesale_price)}</TableCell>
                    <TableCell className="num hidden lg:table-cell text-end">{Number(p.current_qty) < 0 ? <Shortage qty={p.current_qty} /> : p.current_qty != null ? <>{fq(p.current_qty)} <span lang={lang(p.unit)}>{p.unit}</span></>
                      : <span className="text-xs text-muted-foreground">{noQuantity(p)}</span>}</TableCell>
                    <TableCell>
                      <div className="flex flex-wrap items-center gap-1">
                        <KitBadge variant={p.is_active ? "success" : "secondary"}>{p.is_active ? L("نشط", "Active") : L("موقوف", "Inactive")}</KitBadge>
                      </div>
                    </TableCell>
                    {siteState && (
                      <TableCell onClick={(e) => e.stopPropagation()}>
                        {p.is_active && !p.offering_id
                          ? <RowSiteSwitch id={`site-row-${p.id}`} name={name} checked={onSiteIds.has(p.id)}
                                           disabled={rowSite.isPending && rowSite.variables?.id === p.id}
                                           onChange={(on) => rowSite.mutate({ id: p.id, on })} />
                          : <span className="text-muted-foreground">—</span>}
                      </TableCell>
                    )}
                  </TableRow>
                ); })}
              </TableBody>
            </Table>
          </TableShell>
        }>
          <ListRows label={t("الأصناف")}>
            {list.data!.items.map((p) => {
              const name = named(p.name, p.name_en), picked = selected.includes(p.id), short = Number(p.current_qty ?? 0) < 0;
              return (
                <ListRow key={p.id} title={<span lang={lang(name)}>{name}</span>} wholeName openLabel={p.code ? `${name} · ${p.code}` : name}
                         onOpen={() => (picking ? toggle(p.id) : setOpenId(p.id))} pressed={picking ? picked : undefined}
                         lead={picking
                           ? <PickMark on={picked} />
                           : <ProductThumb src={imageSrc(p.image_url, apiUrl)} />}
                         amount={<>{p.price_from && <span className="text-xs font-normal text-muted-foreground">{t("تبدأ من")} </span>}<Money value={Number(p.retail_price)} /></>}
                         details={[p.is_demo && <SampleTag show />,
                                   p.current_qty == null ? noQuantity(p) : short ? <Shortage qty={p.current_qty} /> : <bdi>{fq(p.current_qty)} <span lang={lang(p.unit)}>{p.unit}</span></bdi>]}
                         aside={onSiteIds.has(p.id) && L("على الموقع", "On the site")} />
              );
            })}
          </ListRows>
        </ResponsiveList>
      )}

      <TablePagination page={page} pages={totalPages} onPage={(p) => setPage(p)} pageSize={PAGE} onPageSize={() => setPage(1)} />

      <CatalogSettings open={catalog} onClose={() => setCatalog(false)} />

      <LabelsDialog items={labels ? selected.map((id) => ({ id, copies: 1 })) : null} onClose={() => setLabels(false)} />
      <ProductDetailModal productId={openId} onClose={() => setOpenId(null)} onEdit={(p) => openEdit(p as Product)}
                          site={siteState && openId && (
                            <ProductSiteSwitch id="opened-on-site" checked={onSiteIds.has(openId)} onChange={(on) => !rowSite.isPending && rowSite.mutate({ id: openId, on })} />
                          )} />

      <Modal open={!!editing} onClose={() => setEditing(null)} title={editing?.id ? t("تعديل صنف") : t("صنف جديد")}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!save.isPending && form.name && form.retail_price && !missing.length && !daysProblem && !qtyProblem && !badPrices.length) save.mutate();
          }}
          className="flex flex-col gap-3"
        >
          {ofService && <ItsService id={ofService} />}
          <RecordFormFields
            record="product"
            required={["name", "retail_price"]}
            // The quantity's branch sits beside it, and its name needs the room.
            wide={["image", "slug", "specs", "gallery", "description", ...(warehouses.length > 1 ? ["opening_qty", "barcode"] : [])]}
            first={["name", "retail_price", "cost_price", "opening_qty", "barcode", "image"]}
            detailsOpen={!!editing?.id}
            more={<>
              {siteState && !ofService && <ProductSiteSwitch id="f-product-on_site" checked={onSite} onChange={setOnSite} />}
              {!cats.isLoading && !cats.data?.length && (
                <p className="text-xs text-muted-foreground">{t("لا توجد تصنيفات بعد: يُحفظ الصنف بلا تصنيف، ويمكن إنشاء التصنيفات من «التصنيفات».")}</p>
              )}
              {!!form.category_id && !subcategoriesOf(subs.data ?? [], form.category_id).length && (
                <p className="text-xs text-muted-foreground">{t("هذا التصنيف بلا تصنيفات فرعية — يُحفظ الصنف تحته مباشرة، ويمكن إضافة تصنيف فرعي من «التصنيفات».")}</p>
              )}
            </>}
            extra={extra}
            onExtra={setExtra}
            builtin={{
              name: <Input id="f-product-name" autoFocus={!ofService} disabled={!!ofService} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />,
              name_en: <Input id="f-product-name_en" dir="ltr" disabled={!!ofService} value={form.name_en} onChange={(e) => setForm({ ...form, name_en: e.target.value })} />,
              barcode: <Input id="f-product-barcode" className="num" dir="ltr" value={form.barcode} onChange={(e) => setForm({ ...form, barcode: e.target.value })} />,
              slug: (
                <ProductAddressField id="f-product-slug" value={form.slug} onChange={(v) => setForm({ ...form, slug: v })}
                                     name={form.name} productId={editing?.id} savedName={editing?.name} savedSlug={editing?.slug} />
              ),
              unit: <Input id="f-product-unit" value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })} />,
              description: (
                <BilingualField id="f-product-description" kind="rich" value={{ ar: form.description, en: form.description_en }}
                                ariaLabels={{ ar: t("الوصف بالعربي"), en: t("الوصف بالإنجليزي") }}
                                onChange={(v) => setForm({ ...form, description: v.ar, description_en: v.en })} />
              ),
              warranty: <Input id="f-product-warranty" maxLength={160} placeholder={t("مثلاً: ضمان سنتين من الوكيل")} value={form.warranty} onChange={(e) => setForm({ ...form, warranty: e.target.value })} />,
              warranty_en: <Input id="f-product-warranty_en" dir="ltr" maxLength={160} value={form.warranty_en} onChange={(e) => setForm({ ...form, warranty_en: e.target.value })} />,
              retail_price: (
                <AmountInput id="f-product-retail_price" disabled={!!ofService} value={form.retail_price} onChange={(v) => setForm({ ...form, retail_price: v })} note={!noPrice ? null
                  : wholesaleOnly ? t("هيتباع بالجملة بس، لحد ما تكتب سعر التجزئة.") : t("مش هيتباع لحد ما تكتب له سعر.")} />
              ),
              wholesale_price: <AmountInput id="f-product-wholesale_price" value={form.wholesale_price} onChange={(v) => setForm({ ...form, wholesale_price: v })} />,
              cost_price: (
                <AmountInput id="f-product-cost_price" value={form.cost_price} onChange={(v) => setForm({ ...form, cost_price: v })} note={noCost ? t("من غيرها، كل بيعة هتتحسب في الأرباح مكسب كامل، لحد ما تكتبها.")
                  : keepsAverage ? tf("دي لأمر الشراء الجديد. الأرباح محسوبة على متوسط التكلفة {average}، وبيتغيّر مع البضاعة اللي بتدخل بس.", { average: money(average) }) : null} />
              ),
              tax_code: (
                <Select id="f-product-tax_code" value={form.tax_code} onChange={(e) => setForm({ ...form, tax_code: e.target.value as TaxCode })}>
                  {(vat.data?.codes ?? [{ code: "standard", label: "خاضع للضريبة (14%)" }, { code: "zero", label: "خاضع بنسبة صفر" },
                    { code: "exempt", label: "معفى من الضريبة" }]).map((c) => <option key={c.code} value={c.code}>{t(c.label)}</option>)}
                </Select>
              ),
              kind: <KindSelect id="f-product-kind" disabled={!!ofService} value={form.kind} onChange={(v) => setForm({ ...form, kind: v })} />,
              // A service has nothing to count, and only a new product is given its first count here.
              never_count: form.kind === "service" ? undefined : (
                <NeverCountSwitch id="f-product-never_count" value={form.never_count} onChange={(v) => setForm({ ...form, never_count: v })} />
              ),
              opening_qty: asksQty ? (
                <OpeningQtyField id="f-product-opening_qty" qty={form.opening_qty} unit={form.unit} warehouseId={openingBranch} warehouses={warehouses}
                                 onChange={(q, w) => setForm({ ...form, opening_qty: q, opening_warehouse_id: w })} />
              ) : undefined,
              reorder_point: counted ? (
                <ReorderPointField id="f-product-reorder_point" value={form.reorder_point} unit={form.unit} onChange={(v) => setForm({ ...form, reorder_point: v })} />
              ) : undefined,
              image: <ProductPictureField id="f-product-image" current={editing?.image_url} file={picture} onFile={setPicture} name={form.name} />,
              // A service never runs out: it isn't sold out of stock, and doesn't wait for any.
              allow_backorder: form.kind === "service" ? undefined : (
                <BackorderSwitch id="f-product-allow_backorder" value={form.allow_backorder}
                                 onChange={(v) => setForm({ ...form, allow_backorder: v })} />
              ),
              lead_days: form.kind === "service" ? undefined : (
                <LeadDaysField id="f-product-lead_days" min={form.lead_days_min} max={form.lead_days_max}
                                    onChange={(lo, hi) => setForm({ ...form, lead_days_min: lo, lead_days_max: hi })} />
              ),
              brand_id: <BrandField id="f-product-brand_id" value={form.brand_id} onChange={(v) => setForm({ ...form, brand_id: v })} />,
              compare_at_price: <AmountInput id="f-product-compare_at_price" value={form.compare_at_price} onChange={(v) => setForm({ ...form, compare_at_price: v })} placeholder={t("سعرك قبل الخصم")} />,
              specs: <SpecsField specs={specs.data ?? []} draft={specsDraft} onChange={setSpecsDraft} onManage={() => setCatalog(true)} />,
              gallery: <GalleryField productId={editing?.id} pending={gallery} onPending={setGallery} />,
              // The category is the filing, the subcategory refines it. Both lists are real: a
              // workspace whose catalogue is plain categories files products with the first alone.
              category_id: (
                <Select id="f-product-category_id" value={form.category_id}
                        onChange={(e) => {
                          const next = e.target.value;
                          const keep = subcategoriesOf(subs.data ?? [], next).some((s) => s.id === form.subcategory_id);
                          setForm({ ...form, category_id: next, subcategory_id: keep ? form.subcategory_id : "" });
                        }}>
                  <option value="">{t("— بدون تصنيف —")}</option>
                  {(cats.data ?? []).map((c) => <option key={c.id} value={c.id} lang={lang(named(c.name, c.name_en))}>{named(c.name, c.name_en)}</option>)}
                </Select>
              ),
              subcategory_id: (
                <Select id="f-product-subcategory_id" value={form.subcategory_id}
                        onChange={(e) => setForm({ ...form, subcategory_id: e.target.value })}>
                  <option value="">{t("— بدون تصنيف فرعي —")}</option>
                  {subcategoriesOf(subs.data ?? [], form.category_id).map((s) => (
                    <option key={s.id} value={s.id} lang={lang(named(s.name, s.name_en))}>{named(s.name, s.name_en)}</option>
                  ))}
                </Select>
              ),
            }}
          />
          {badPrices.length > 0 && <p className="text-xs text-destructive-ink">{tf("راجع الأرقام في: {fields}", { fields: badPrices.map(([, label]) => t(label)).join(t("، ")) })}</p>}
          {missing.length > 0 && <p className="text-xs text-muted-foreground">{tf("حقول مطلوبة: {fields}", { fields: missing.join(t("، ")) })}</p>}
          {save.isError && <ErrorBox message={(save.error as Error).message} />}
          <Button
            type="submit"
            className="h-11 w-full font-bold"
            disabled={save.isPending || !form.name || !form.retail_price || missing.length > 0 || !!daysProblem || qtyProblem || pointProblem || badPrices.length > 0}
          >
            {save.isPending ? <Spinner /> : t("حفظ الصنف")}
          </Button>
        </form>
      </Modal>
    </div>
  );
}

/** The row's small picture, so a product is recognised at a glance; a quiet frame when it has none. */
function ProductThumb({ src }: { src: string | null }) {
  const [broken, setBroken] = useState(false);
  return (
    <span className="flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-border bg-background" aria-hidden="true">
      {src && !broken
        ? <img src={src} alt="" loading="lazy" className="size-full object-cover" onError={() => setBroken(true)} />
        : <ImageOff className="size-4 text-muted-foreground/70" />}
    </span>
  );
}
