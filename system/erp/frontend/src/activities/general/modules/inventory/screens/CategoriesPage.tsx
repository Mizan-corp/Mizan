// Categories and their subcategories (INV-9): add, rename, move a subcategory, delete one no active
// product uses. A product is filed under a subcategory; a category groups subcategories. Each has an
// optional English name the English site shows (E1-06), and a category a photo of its own for the site.
import { useState } from "react";
import { BilingualField } from "@app/framework/BilingualField";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FolderPlus, FolderTree, Pencil, Plus, Trash2 } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { api, apiUrl } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { Badge, Button, ConfirmDialog, Empty, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { type Category, type Subcategory, useCategories, useSubcategories } from "../api";
import { InventoryHeader } from "../components/InventoryHeader";
import { ProductPictureField, uploadCategoryImage } from "../components/ProductPicture";
import { groupSubcategories, imageSrc } from "../lib";
import { useErpText } from "@app/lib/erpStrings";
import "../inventoryStrings";
import { SampleTag } from "@app/components/SampleTag";

type Form =
  | { kind: "category"; id?: string; name: string; name_en: string; code: string }
  | { kind: "subcategory"; id?: string; name: string; name_en: string; code: string; category_id: string };
type Deleting = { kind: "category"; row: Category } | { kind: "subcategory"; row: Subcategory };

export default function CategoriesPage() {
  const qc = useQueryClient();
  const { toast } = useToast();
  const manage = useAuth((s) => s.can)("inventory");
  const { t, tf, named, lang, en } = useErpText();
  const cats = useCategories();
  const subs = useSubcategories();
  const [form, setForm] = useState<Form | null>(null);
  const [deleting, setDeleting] = useState<Deleting | null>(null);
  // The category's own photo, sent once the category exists: a file to upload, or the stored one to take off.
  const [picture, setPicture] = useState<File | null>(null);
  const [unpictured, setUnpictured] = useState(false);
  const stored = form?.kind === "category" ? cats.data?.find((c) => c.id === form.id)?.image_url : null;
  const open = (f: Form | null) => { setForm(f); setPicture(null); setUnpictured(false); };

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["categories"] });
    qc.invalidateQueries({ queryKey: ["subcategories"] });
  };

  const save = useMutation({
    mutationFn: async (f: Form) => {
      // An emptied English name is sent as "" so the server clears it.
      const names = { name: f.name.trim(), name_en: f.name_en.trim() };
      const body = f.kind === "category"
        ? { ...names, code: f.code.trim() || null }
        : { ...names, code: f.code.trim() || null, category_id: f.category_id };
      const base = f.kind === "category" ? "/categories" : "/subcategories";
      const row = await (f.id ? api.put<{ id: string }>(`${base}/${f.id}`, body) : api.post<{ id: string }>(base, body));
      if (f.kind === "subcategory") return null;
      // The category is saved by now: a refused photo says so by itself.
      try {
        if (picture) await uploadCategoryImage(f.id ?? row.id, picture);
        else if (unpictured && stored) await api.del(`/categories/${f.id}/image`);
      } catch (e) { return (e as Error).message; }
      return null;
    },
    onSuccess: (pictureError, f) => {
      if (pictureError) toast("error", tf("حُفظ التصنيف، لكن صورته لم تتغيّر: {error}", { error: pictureError }));
      else toast("success", f.id ? t("حُفظ التعديل") : f.kind === "category" ? t("أُضيف التصنيف") : t("أُضيف التصنيف الفرعي"));
      open(null);
      refresh();
    },
  });

  const remove = useMutation({
    mutationFn: (d: Deleting) => api.del(`/${d.kind === "category" ? "categories" : "subcategories"}/${d.row.id}`),
    onSuccess: () => { toast("success", t("حُذف")); setDeleting(null); refresh(); },
    onError: (e) => { setDeleting(null); toast("error", (e as Error).message); },
  });

  const groups = groupSubcategories(cats.data ?? [], subs.data ?? []);
  const loading = cats.isLoading || subs.isLoading;
  const failed = cats.isError ? cats : subs.isError ? subs : null;
  const valid = !!form && !!form.name.trim() && (form.kind === "category" || !!form.category_id);

  return (
    <div className="flex flex-col gap-6">
      <InventoryHeader
        title={t("التصنيفات")}
        subtitle={t("تُرتَّب الأصناف في تصنيفات فرعية داخل تصنيفات رئيسية؛ يُحذف التصنيف إذا لم يرتبط به صنف نشط")}
        actions={manage && (
          <Button onClick={() => open({ kind: "category", name: "", name_en: "", code: "" })}>
            <FolderPlus className="size-4" /> {t("تصنيف جديد")}
          </Button>
        )}
      />

      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-36 w-full rounded-2xl" />)}</div>
      ) : failed ? (
        <ErrorBox message={(failed.error as Error).message} onRetry={() => { cats.refetch(); subs.refetch(); }} />
      ) : !groups.length ? (
        <Empty text={t("لا توجد تصنيفات بعد")} hint={t("أضف تصنيفاً رئيسياً (مثل «مشروبات») ثم تصنيفاته الفرعية (مثل «عصائر»).")}
               icon={<FolderTree className="size-10" />}
               action={manage && <Button onClick={() => open({ kind: "category", name: "", name_en: "", code: "" })}><FolderPlus className="size-4" /> {t("تصنيف جديد")}</Button>} />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {groups.map(({ category, subcategories }) => { const catName = named(category.name, category.name_en); return (
            <section key={category.id} className="flex flex-col gap-3 rounded-2xl border border-line bg-card p-4">
              <div className="flex items-center justify-between gap-2">
                {category.image_url && <img src={imageSrc(category.image_url, apiUrl)!} alt="" loading="lazy" className="size-10 shrink-0 rounded-lg border border-line bg-elevated object-cover" />}
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2"><h2 className="truncate text-base font-bold" lang={lang(catName)}>{catName}</h2><SampleTag show={category.is_demo} /></div>
                  {!en && category.name_en && <span className="block truncate text-xs text-muted" lang="en" dir="ltr">{category.name_en}</span>}
                  {category.code && <span className="code text-[11px] text-muted" dir="ltr">{category.code}</span>}
                </div>
                {manage && (
                  <div className="flex shrink-0 gap-1">
                    <Button variant="ghost" size="icon" className="size-8 px-0!" aria-label={tf("تعديل {name}", { name: catName })}
                            onClick={() => open({ kind: "category", id: category.id, name: category.name, name_en: category.name_en ?? "", code: category.code ?? "" })}>
                      <Pencil className="size-4" />
                    </Button>
                    <Button variant="ghost" size="icon" className="size-8 px-0!" aria-label={tf("حذف {name}", { name: catName })}
                            onClick={() => setDeleting({ kind: "category", row: category })}>
                      <Trash2 className="size-4 text-destructive" />
                    </Button>
                  </div>
                )}
              </div>
              {subcategories.length ? (
                <ul className="divide-y divide-line/60 rounded-xl border border-line/70">
                  {subcategories.map((s) => { const subName = named(s.name, s.name_en); return (
                    <li key={s.id} className="flex items-center justify-between gap-2 px-3 py-2 text-sm">
                      <span className="min-w-0 truncate"><span lang={lang(subName)}>{subName}</span>
                        {!en && s.name_en && <span className="mx-2 text-xs text-muted" lang="en" dir="ltr">{s.name_en}</span>}
                        {s.code && <span className="code mx-2 text-[11px] text-muted" dir="ltr">{s.code}</span>}</span>
                      {manage && (
                        <span className="flex shrink-0 gap-1">
                          <Button variant="ghost" size="icon" className="size-7 px-0!" aria-label={tf("تعديل {name}", { name: subName })}
                                  onClick={() => open({ kind: "subcategory", id: s.id, name: s.name, name_en: s.name_en ?? "", code: s.code ?? "", category_id: s.category_id })}>
                            <Pencil className="size-3.5" />
                          </Button>
                          <Button variant="ghost" size="icon" className="size-7 px-0!" aria-label={tf("حذف {name}", { name: subName })}
                                  onClick={() => setDeleting({ kind: "subcategory", row: s })}>
                            <Trash2 className="size-3.5 text-destructive" />
                          </Button>
                        </span>
                      )}
                    </li>
                  ); })}
                </ul>
              ) : (
                <p className="text-xs text-muted"><Badge tone="warning">{t("بلا تصنيفات فرعية")}</Badge> {t("أضف تصنيفاً فرعياً لتضع فيه الأصناف.")}</p>
              )}
              {manage && (
                <Button variant="outline" size="sm" className="self-start"
                        onClick={() => open({ kind: "subcategory", name: "", name_en: "", code: "", category_id: category.id })}>
                  <Plus className="size-4" /> {t("تصنيف فرعي")}
                </Button>
              )}
            </section>
          ); })}
        </div>
      )}

      <Modal open={!!form} onClose={() => open(null)}
             title={!form ? "" : form.kind === "category" ? (form.id ? t("تعديل التصنيف") : t("تصنيف جديد")) : (form.id ? t("تعديل التصنيف الفرعي") : t("تصنيف فرعي جديد"))}>
        {form && (
          <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (valid && !save.isPending) save.mutate(form); }}>
            {form.kind === "subcategory" && (
              <div>
                <label htmlFor="cat-parent" className="mb-1 block text-xs font-semibold text-muted">{t("التصنيف الرئيسي")} *</label>
                <Select id="cat-parent" value={form.category_id} onChange={(e) => setForm({ ...form, category_id: e.target.value })}>
                  {(cats.data ?? []).map((c) => <option key={c.id} value={c.id} lang={lang(named(c.name, c.name_en))}>{named(c.name, c.name_en)}</option>)}
                </Select>
              </div>
            )}
            <BilingualField id="cat-name" label={t("الاسم")} required autoFocus maxLength={128}
                            value={{ ar: form.name, en: form.name_en }}
                            onChange={(v) => setForm({ ...form, name: v.ar, name_en: v.en })} />
            <div>
              <label htmlFor="cat-code" className="mb-1 block text-xs font-semibold text-muted">{t("الكود (اختياري، للترتيب)")}</label>
              <Input id="cat-code" className="code" dir="ltr" maxLength={32} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
            </div>
            {form.kind === "category" && (
              <div>
                <label htmlFor="cat-photo" className="mb-1 block text-xs font-semibold text-muted">{t("صورة التصنيف في الموقع (اختياري)")}</label>
                <ProductPictureField id="cat-photo" current={unpictured ? null : stored} file={picture} onFile={setPicture} name={form.name}
                                     onRemove={() => setUnpictured(true)} pending={t("تُرفع الصورة مع حفظ التصنيف.")}
                                     hint={t("من غيرها تظهر صورة أحدث صنف له صورة، فإن لم توجد ظهرت أيقونة. JPEG أو PNG أو WebP حتى 5 ميجابايت.")} />
              </div>
            )}
            {save.isError && <ErrorBox message={(save.error as Error).message} />}
            <Button type="submit" className="h-10 w-full font-bold" disabled={!valid || save.isPending}>
              {save.isPending ? <Spinner /> : t("حفظ")}
            </Button>
          </form>
        )}
      </Modal>

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={() => deleting && remove.mutate(deleting)}
        title={deleting ? tf("حذف «{name}»", { name: named(deleting.row.name, deleting.row.name_en) }) : ""}
        message={deleting?.kind === "category"
          ? t("يُحذف التصنيف وتصنيفاته الفرعية. يُرفض الحذف إذا ارتبط بها صنف نشط؛ الأصناف الموقوفة تبقى بلا تصنيف.")
          : t("يُحذف التصنيف الفرعي. يُرفض الحذف إذا ارتبط به صنف نشط؛ الأصناف الموقوفة تبقى بلا تصنيف.")}
        confirmLabel={t("حذف")}
      />
    </div>
  );
}
