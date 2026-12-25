/**
 * What a product sells online with (ADR-020 P2-D1): its brand, the shop's own previous price, its
 * specs and its extra photos, plus the screen where the brands and the specs themselves are kept
 * («الماركات والمواصفات»).
 *
 * The website reads these through the products consent; nothing here decides what a visitor sees.
 * Specs and photos belong to a saved product: on a new product they are kept in the form and sent
 * once the product exists, like the main picture.
 */
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, ImagePlus, Pencil, Plus, Trash2, X } from "lucide-react";
import { api, apiUrl } from "@/lib/api";
import { Button, ConfirmDialog, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { imageSrc } from "../lib";
import { PRODUCT_IMAGE_TYPES, pictureProblem } from "./ProductPicture";

export interface Brand { id: string; name: string; name_en: string | null; products: number }
export interface Spec {
  id: string; key: string; name: string; name_en: string | null; unit: string | null; on_card: boolean;
  position: number; products: number;
}
export interface SpecValue { attribute_id: string; key: string; name: string; name_en: string | null; unit: string | null; value: string; value_en: string | null }
export interface ProductImage { id: string; image_url: string; position: number }
/** A spec value being edited: the Arabic value and the English one. */
export type SpecDraft = Record<string, { value: string; value_en: string }>;

export const MAX_EXTRA_IMAGES = 11;
const BRANDS_KEY = ["brands"] as const;
const SPECS_KEY = ["product-specs"] as const;
const NEW_BRAND = "__new__";

export function useBrands() {
  return useQuery({ queryKey: BRANDS_KEY, queryFn: () => api.get<Brand[]>("/brands"), staleTime: 30_000 });
}

export function useSpecs() {
  return useQuery({ queryKey: SPECS_KEY, queryFn: () => api.get<Spec[]>("/product-specs"), staleTime: 30_000 });
}

export function useProductSpecs(productId: string | undefined) {
  return useQuery({
    queryKey: ["product-specs-values", productId],
    queryFn: () => api.get<SpecValue[]>(`/products/${productId}/specs`),
    enabled: !!productId,
  });
}

export function useProductImages(productId: string | undefined) {
  return useQuery({
    queryKey: ["product-images", productId],
    queryFn: () => api.get<ProductImage[]>(`/products/${productId}/images`),
    enabled: !!productId,
  });
}

/** The spec values as the form edits them, from what the product has. */
export function specDraft(values: SpecValue[] | undefined): SpecDraft {
  const out: SpecDraft = {};
  for (const v of values ?? []) out[v.attribute_id] = { value: v.value, value_en: v.value_en ?? "" };
  return out;
}

/** The body of PUT /products/{id}/specs: every spec with an Arabic value, in the specs' order. */
export function specsBody(specs: Spec[], draft: SpecDraft) {
  return {
    values: specs
      .filter((s) => draft[s.id]?.value.trim())
      .map((s) => ({ attribute_id: s.id, value: draft[s.id].value.trim(), value_en: draft[s.id].value_en.trim() || null })),
  };
}

export function saveProductSpecs(productId: string, specs: Spec[], draft: SpecDraft) {
  return api.put<SpecValue[]>(`/products/${productId}/specs`, specsBody(specs, draft));
}

export function uploadExtraImage(productId: string, file: File) {
  const form = new FormData();
  form.append("file", file);
  return api.postForm<ProductImage>(`/products/${productId}/images`, form);
}

/** «الماركة»: pick one of the shop's brands, or add a new one right here. */
export function BrandField({ id, value, onChange }: { id: string; value: string; onChange: (id: string) => void }) {
  const qc = useQueryClient();
  const brands = useBrands();
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const add = useMutation({
    mutationFn: () => api.post<Brand>("/brands", { name: name.trim() }),
    onSuccess: (b) => {
      qc.invalidateQueries({ queryKey: BRANDS_KEY });
      onChange(b.id);
      setAdding(false);
      setName("");
    },
  });
  if (adding) {
    return (
      <div className="flex flex-col gap-1">
        <div className="flex gap-2">
          <Input id={id} autoFocus maxLength={128} placeholder="اسم الماركة" value={name} onChange={(e) => setName(e.target.value)}
                 onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (name.trim()) add.mutate(); } }} />
          <Button type="button" disabled={!name.trim() || add.isPending} onClick={() => add.mutate()}>
            {add.isPending ? <Spinner /> : "أضف"}
          </Button>
          <Button type="button" variant="ghost" onClick={() => setAdding(false)} aria-label="إلغاء"><X className="size-4" /></Button>
        </div>
        {add.isError && <p className="text-xs text-danger">{(add.error as Error).message}</p>}
      </div>
    );
  }
  return (
    <Select id={id} value={value} onChange={(e) => (e.target.value === NEW_BRAND ? setAdding(true) : onChange(e.target.value))}>
      <option value="">— بدون ماركة —</option>
      {(brands.data ?? []).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
      <option value={NEW_BRAND}>+ ماركة جديدة…</option>
    </Select>
  );
}

/** «المواصفات»: a value per spec the shop defined, in Arabic and (optionally) English. */
export function SpecsField({ specs, draft, onChange, onManage }: {
  specs: Spec[]; draft: SpecDraft; onChange: (next: SpecDraft) => void; onManage?: () => void;
}) {
  if (!specs.length) {
    return (
      <p className="text-xs text-muted">
        لسه مفيش مواصفات. عرّف المواصفات اللي بتوصف بيها أصنافك (الرامات، الشاشة…) مرة واحدة
        {onManage && <> من <button type="button" className="font-semibold text-primary underline" onClick={onManage}>«الماركات والمواصفات»</button></>}.
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-2" role="group" aria-label="المواصفات">
      {specs.map((s) => {
        const v = draft[s.id] ?? { value: "", value_en: "" };
        const label = s.name + (s.unit ? ` (${s.unit})` : "");
        return (
          <div key={s.id} className="grid grid-cols-[minmax(0,8rem)_1fr_1fr] items-center gap-2">
            <label htmlFor={`spec-${s.id}`} className="truncate text-xs font-semibold text-muted">{label}</label>
            {/* dir="auto": a value like "800 DPI" reads left to right, not «DPI 800» (sf3 trial); an
                empty box stays right to left for its Arabic placeholder. */}
            <Input id={`spec-${s.id}`} dir={v.value ? "auto" : "rtl"} maxLength={120} value={v.value} placeholder="بالعربي"
                   onChange={(e) => onChange({ ...draft, [s.id]: { ...v, value: e.target.value } })} />
            <Input dir="ltr" maxLength={120} value={v.value_en} placeholder="English" aria-label={`${s.name_en ?? s.name} (English)`}
                   onChange={(e) => onChange({ ...draft, [s.id]: { ...v, value_en: e.target.value } })} />
          </div>
        );
      })}
    </div>
  );
}

/** «صور زيادة»: the photos after the main picture, in the order the site shows them. A saved product
    uploads, reorders and removes at once; a new one keeps the chosen files until it is saved. */
export function GalleryField({ productId, pending, onPending }: {
  productId?: string; pending: File[]; onPending: (files: File[]) => void;
}) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const images = useProductImages(productId);
  const [problem, setProblem] = useState<string | null>(null);
  const saved = images.data ?? [];
  const refresh = () => qc.invalidateQueries({ queryKey: ["product-images", productId] });
  const upload = useMutation({
    mutationFn: async (files: File[]) => { for (const f of files) await uploadExtraImage(productId!, f); },
    onSettled: refresh,
    onError: (e) => toast("error", (e as Error).message),
  });
  const order = useMutation({
    mutationFn: (ids: string[]) => api.put<ProductImage[]>(`/products/${productId}/images/order`, { ids }),
    onSettled: refresh,
  });
  const remove = useMutation({
    mutationFn: (imageId: string) => api.del(`/products/${productId}/images/${imageId}`),
    onSettled: refresh,
  });
  const previews = useMemo(() => pending.map((f) => URL.createObjectURL(f)), [pending]);
  useEffect(() => () => previews.forEach((u) => URL.revokeObjectURL(u)), [previews]);
  const count = saved.length + pending.length;

  function pick(list: FileList | null) {
    setProblem(null);
    const files = Array.from(list ?? []);
    const bad = files.map(pictureProblem).find(Boolean);
    if (bad) { setProblem(bad); return; }
    const room = MAX_EXTRA_IMAGES - count;
    if (files.length > room) setProblem(`الصنف ياخد لحد ${MAX_EXTRA_IMAGES} صورة زيادة.`);
    const take = files.slice(0, Math.max(room, 0));
    if (!take.length) return;
    if (productId) upload.mutate(take);
    else onPending([...pending, ...take]);
  }
  function move(i: number, by: -1 | 1) {
    const ids = saved.map((s) => s.id);
    const j = i + by;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    order.mutate(ids);
  }

  return (
    <div className="flex flex-col gap-2">
      <ul className="flex flex-wrap gap-2" aria-label="صور زيادة">
        {saved.map((img, i) => (
          <li key={img.id} className="relative flex flex-col items-center gap-1">
            <img src={imageSrc(img.image_url, apiUrl) ?? ""} alt={`صورة ${i + 2}`} className="size-16 rounded-lg border border-line object-cover" />
            <span className="flex gap-0.5">
              <button type="button" className="rounded p-1 hover:bg-elevated disabled:opacity-40" aria-label="قبلها" disabled={i === 0 || order.isPending} onClick={() => move(i, -1)}><ArrowUp className="size-3.5 rotate-90 rtl:-rotate-90" /></button>
              <button type="button" className="rounded p-1 hover:bg-elevated disabled:opacity-40" aria-label="بعدها" disabled={i === saved.length - 1 || order.isPending} onClick={() => move(i, 1)}><ArrowDown className="size-3.5 rotate-90 rtl:-rotate-90" /></button>
              <button type="button" className="rounded p-1 text-danger hover:bg-elevated" aria-label="شيل الصورة" disabled={remove.isPending} onClick={() => remove.mutate(img.id)}><Trash2 className="size-3.5" /></button>
            </span>
          </li>
        ))}
        {pending.map((f, i) => (
          <li key={previews[i]} className="relative flex flex-col items-center gap-1">
            <img src={previews[i]} alt={f.name} className="size-16 rounded-lg border border-dashed border-line object-cover" />
            <button type="button" className="rounded p-1 text-danger hover:bg-elevated" aria-label="شيل الصورة"
                    onClick={() => onPending(pending.filter((_, k) => k !== i))}><Trash2 className="size-3.5" /></button>
          </li>
        ))}
        {count < MAX_EXTRA_IMAGES && (
          <li>
            <label className="flex size-16 cursor-pointer items-center justify-center rounded-lg border border-dashed border-line text-muted hover:bg-elevated">
              {upload.isPending ? <Spinner /> : <ImagePlus className="size-5" aria-hidden />}
              <span className="sr-only">أضف صور</span>
              <input type="file" multiple hidden accept={PRODUCT_IMAGE_TYPES.join(",")}
                     onChange={(e) => { pick(e.target.files); e.target.value = ""; }} />
            </label>
          </li>
        )}
      </ul>
      <p className="text-xs text-muted">بتظهر بعد الصورة الأساسية في صفحة المنتج على الموقع. لحد {MAX_EXTRA_IMAGES} صورة.</p>
      {problem && <p className="text-xs text-danger" role="alert">{problem}</p>}
    </div>
  );
}

type BrandForm = { id?: string; name: string; name_en: string };
type SpecForm = { id?: string; name: string; name_en: string; unit: string; on_card: boolean };

/** «الماركات والمواصفات»: the brands the shop sells and the specs it describes products by. */
export function CatalogSettings({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const brands = useBrands();
  const specs = useSpecs();
  const [tab, setTab] = useState<"brands" | "specs">("brands");
  const [brand, setBrand] = useState<BrandForm | null>(null);
  const [spec, setSpec] = useState<SpecForm | null>(null);
  const [deleting, setDeleting] = useState<{ kind: "brand" | "spec"; id: string; name: string; products: number } | null>(null);
  const refresh = () => { qc.invalidateQueries({ queryKey: BRANDS_KEY }); qc.invalidateQueries({ queryKey: SPECS_KEY }); };

  const saveBrand = useMutation({
    mutationFn: (f: BrandForm) => {
      const body = { name: f.name.trim(), name_en: f.name_en.trim() || null };
      return f.id ? api.put(`/brands/${f.id}`, body) : api.post("/brands", body);
    },
    onSuccess: () => { setBrand(null); refresh(); toast("success", "اتحفظت"); },
  });
  const saveSpec = useMutation({
    mutationFn: (f: SpecForm) => {
      const body = { name: f.name.trim(), name_en: f.name_en.trim() || null, unit: f.unit.trim() || null, on_card: f.on_card };
      return f.id ? api.put(`/product-specs/${f.id}`, body) : api.post("/product-specs", body);
    },
    onSuccess: () => { setSpec(null); refresh(); toast("success", "اتحفظت"); },
  });
  const order = useMutation({
    mutationFn: (ids: string[]) => api.put("/product-specs/order", { ids }),
    onSettled: refresh,
  });
  const remove = useMutation({
    mutationFn: (d: { kind: "brand" | "spec"; id: string }) => api.del(d.kind === "brand" ? `/brands/${d.id}` : `/product-specs/${d.id}`),
    onSuccess: () => { setDeleting(null); refresh(); toast("success", "اتشالت"); },
    onError: (e) => { setDeleting(null); toast("error", (e as Error).message); },
  });
  const list = specs.data ?? [];
  function move(i: number, by: -1 | 1) {
    const ids = list.map((s) => s.id);
    const j = i + by;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    order.mutate(ids);
  }
  const onCard = list.filter((s) => s.on_card).slice(0, 3).map((s) => s.name);

  return (
    <Modal open={open} onClose={onClose} title="الماركات والمواصفات">
      <div className="flex flex-col gap-4">
        <div role="tablist" className="flex gap-2">
          {(["brands", "specs"] as const).map((t) => (
            <button key={t} role="tab" type="button" aria-selected={tab === t}
                    className={`rounded-full px-4 py-1.5 text-sm font-semibold ${tab === t ? "bg-primary text-primary-foreground" : "bg-elevated text-muted"}`}
                    onClick={() => setTab(t)}>{t === "brands" ? "الماركات" : "المواصفات"}</button>
          ))}
        </div>
        {tab === "brands" ? (
          <section className="flex flex-col gap-2" aria-label="الماركات">
            <p className="text-xs text-muted">الماركة بتظهر فوق اسم المنتج في الموقع، والعميل يقدر يفلتر بيها في المتجر.</p>
            {brands.isError && <ErrorBox message={(brands.error as Error).message} />}
            <ul className="divide-y divide-line rounded-lg border border-line">
              {(brands.data ?? []).map((b) => (
                <li key={b.id} className="flex items-center gap-2 px-3 py-2">
                  <span className="min-w-0 flex-1 truncate font-semibold">{b.name}{b.name_en && b.name_en !== b.name && <span className="ms-2 text-xs text-muted" dir="ltr">{b.name_en}</span>}</span>
                  <span className="text-xs text-muted">{b.products} صنف</span>
                  <Button size="sm" variant="ghost" aria-label={`عدّل ${b.name}`} onClick={() => setBrand({ id: b.id, name: b.name, name_en: b.name_en ?? "" })}><Pencil className="size-4" /></Button>
                  <Button size="sm" variant="ghost" aria-label={`احذف ${b.name}`} onClick={() => setDeleting({ kind: "brand", id: b.id, name: b.name, products: b.products })}><Trash2 className="size-4" /></Button>
                </li>
              ))}
              {!brands.isLoading && !brands.data?.length && <li className="px-3 py-3 text-sm text-muted">لسه مفيش ماركات.</li>}
            </ul>
            <Button variant="outline" className="self-start" onClick={() => setBrand({ name: "", name_en: "" })}><Plus className="size-4" /> ماركة</Button>
          </section>
        ) : (
          <section className="flex flex-col gap-2" aria-label="المواصفات">
            <p className="text-xs text-muted">
              المواصفات بتظهر جدول في صفحة المنتج. اللي عليها «على الكارت» (أول 3) بتظهر سطر صغير تحت الاسم في المتجر
              {onCard.length > 0 && <>: {onCard.join(" · ")}</>}.
            </p>
            {specs.isError && <ErrorBox message={(specs.error as Error).message} />}
            <ul className="divide-y divide-line rounded-lg border border-line">
              {list.map((s, i) => (
                <li key={s.id} className="flex items-center gap-2 px-3 py-2">
                  <span className="flex flex-col">
                    <button type="button" aria-label={`${s.name} لفوق`} disabled={i === 0 || order.isPending} className="disabled:opacity-30" onClick={() => move(i, -1)}><ArrowUp className="size-3.5" /></button>
                    <button type="button" aria-label={`${s.name} لتحت`} disabled={i === list.length - 1 || order.isPending} className="disabled:opacity-30" onClick={() => move(i, 1)}><ArrowDown className="size-3.5" /></button>
                  </span>
                  <span className="min-w-0 flex-1 truncate font-semibold">{s.name}{s.unit && <span className="ms-1 text-xs text-muted">({s.unit})</span>}</span>
                  {s.on_card && <span className="rounded-full bg-elevated px-2 py-0.5 text-xs">على الكارت</span>}
                  <span className="text-xs text-muted">{s.products} صنف</span>
                  <Button size="sm" variant="ghost" aria-label={`عدّل ${s.name}`} onClick={() => setSpec({ id: s.id, name: s.name, name_en: s.name_en ?? "", unit: s.unit ?? "", on_card: s.on_card })}><Pencil className="size-4" /></Button>
                  <Button size="sm" variant="ghost" aria-label={`احذف ${s.name}`} onClick={() => setDeleting({ kind: "spec", id: s.id, name: s.name, products: s.products })}><Trash2 className="size-4" /></Button>
                </li>
              ))}
              {!specs.isLoading && !list.length && <li className="px-3 py-3 text-sm text-muted">لسه مفيش مواصفات.</li>}
            </ul>
            <Button variant="outline" className="self-start" onClick={() => setSpec({ name: "", name_en: "", unit: "", on_card: false })}><Plus className="size-4" /> مواصفة</Button>
          </section>
        )}
      </div>

      <Modal open={!!brand} onClose={() => setBrand(null)} title={brand?.id ? "تعديل الماركة" : "ماركة جديدة"}>
        {brand && (
          <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (brand.name.trim()) saveBrand.mutate(brand); }}>
            <label className="text-xs font-semibold text-muted" htmlFor="brand-name">الاسم *</label>
            <Input id="brand-name" autoFocus maxLength={128} value={brand.name} onChange={(e) => setBrand({ ...brand, name: e.target.value })} />
            <label className="text-xs font-semibold text-muted" htmlFor="brand-name-en">الاسم بالإنجليزي</label>
            <Input id="brand-name-en" dir="ltr" maxLength={128} value={brand.name_en} onChange={(e) => setBrand({ ...brand, name_en: e.target.value })} />
            {saveBrand.isError && <ErrorBox message={(saveBrand.error as Error).message} />}
            <Button type="submit" disabled={!brand.name.trim() || saveBrand.isPending}>{saveBrand.isPending ? <Spinner /> : "حفظ"}</Button>
          </form>
        )}
      </Modal>

      <Modal open={!!spec} onClose={() => setSpec(null)} title={spec?.id ? "تعديل المواصفة" : "مواصفة جديدة"}>
        {spec && (
          <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (spec.name.trim()) saveSpec.mutate(spec); }}>
            <label className="text-xs font-semibold text-muted" htmlFor="spec-name">الاسم *</label>
            <Input id="spec-name" autoFocus maxLength={64} placeholder="مثلًا: الرامات" value={spec.name} onChange={(e) => setSpec({ ...spec, name: e.target.value })} />
            <label className="text-xs font-semibold text-muted" htmlFor="spec-name-en">الاسم بالإنجليزي</label>
            <Input id="spec-name-en" dir="ltr" maxLength={64} placeholder="RAM" value={spec.name_en} onChange={(e) => setSpec({ ...spec, name_en: e.target.value })} />
            <label className="text-xs font-semibold text-muted" htmlFor="spec-unit">الوحدة (اختياري)</label>
            <Input id="spec-unit" dir="ltr" maxLength={16} placeholder="GB" value={spec.unit} onChange={(e) => setSpec({ ...spec, unit: e.target.value })} />
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={spec.on_card} onChange={(e) => setSpec({ ...spec, on_card: e.target.checked })} />
              على الكارت في المتجر (أول 3 بس)
            </label>
            {saveSpec.isError && <ErrorBox message={(saveSpec.error as Error).message} />}
            <Button type="submit" disabled={!spec.name.trim() || saveSpec.isPending}>{saveSpec.isPending ? <Spinner /> : "حفظ"}</Button>
          </form>
        )}
      </Modal>

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={() => deleting && remove.mutate(deleting)}
        title={deleting ? `حذف «${deleting.name}»` : ""}
        message={deleting?.kind === "brand"
          ? `الأصناف اللي عليها الماركة دي (${deleting.products}) هتفضل من غير ماركة.`
          : `قيم المواصفة دي في ${deleting?.products ?? 0} صنف هتتشال.`}
        confirmLabel="حذف"
      />
    </Modal>
  );
}
