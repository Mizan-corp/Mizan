/**
 * Layout Studio (superadmin only): edits an activity's layout per role — menu groups, home
 * screen, dashboard widgets — as a draft, then publishes. Right: the screen and widget
 * library. Middle: a live preview of the app as the role sees it. Left: the inspector for the
 * selected item. Top: activity, roles, draft state, publish. Bottom: counters.
 */
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Navigate } from "react-router-dom";
import {
  ArrowDown, ArrowUp, Check, Copy, Eye, EyeOff, GripVertical, LayoutGrid, Monitor, Plus,
  RotateCcw, Search, Store, Trash2, UploadCloud,
} from "lucide-react";
import { useAuth } from "@/stores/auth";
import { iconFor } from "@app/lib/nav";
import { layoutStudioApi, type LayoutState } from "./api";
import * as E from "./layoutEdit";
import type { RoleLayout } from "./layoutEdit";

function IconBtn({ title, onClick, children, danger = false }: {
  title: string; onClick: () => void; children: React.ReactNode; danger?: boolean;
}) {
  return (
    <button type="button" title={title} onClick={onClick}
            className={`rounded-md p-1 text-current opacity-50 hover:bg-black/10 hover:opacity-100 ${danger ? "hover:text-red-300" : ""}`}>
      {children}
    </button>
  );
}

export default function LayoutStudioPage() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const [activity, setActivity] = useState("retail");
  const [role, setRole] = useState("cashier");
  const [edit, setEdit] = useState<RoleLayout | null>(null);
  const [preview, setPreview] = useState(false);
  const [zoom, setZoom] = useState(75);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<{ group: number; item: number } | null>(null);

  const activities = useQuery({ queryKey: ["layout-studio", "activities"], queryFn: layoutStudioApi.activities });
  const roles = useQuery({ queryKey: ["layout-studio", "roles"], queryFn: layoutStudioApi.roles });
  const layout = useQuery({
    queryKey: ["layout-studio", "layout", activity, role],
    queryFn: () => layoutStudioApi.layout(activity, role),
  });

  // The editor starts from the saved draft, else today's effective layout.
  useEffect(() => {
    if (layout.data) {
      setEdit(E.normalize(layout.data.draft ?? layout.data.effective));
      setSelected(null);
    }
  }, [layout.data]);

  const dirty = useMemo(
    () => Boolean(edit && layout.data && !E.sameLayout(edit, E.normalize(layout.data.draft ?? layout.data.effective))),
    [edit, layout.data],
  );

  const invalidate = (data: LayoutState) => {
    qc.setQueryData(["layout-studio", "layout", activity, role], data);
    setEdit(E.normalize(data.draft ?? data.effective));
  };
  const save = useMutation({
    mutationFn: () => layoutStudioApi.saveDraft(activity, role, E.toPayload(edit!)),
    onSuccess: invalidate,
  });
  const publish = useMutation({ mutationFn: () => layoutStudioApi.publish(activity, role), onSuccess: invalidate });
  const reset = useMutation({ mutationFn: () => layoutStudioApi.reset(activity, role), onSuccess: invalidate });

  if (!user?.is_superadmin) return <Navigate to="/" replace />;
  if (!edit || !layout.data) {
    return <div className="p-10 text-center text-sm text-muted-foreground">…جاري تحميل استوديو التخطيط</div>;
  }

  const state = layout.data;
  const screensById = new Map(state.library.screens.map((s) => [s.id, s]));
  const widgetsById = new Map(state.library.widgets.map((w) => [w.id, w]));
  const shown = preview ? E.normalize(state.preview) : edit;
  const mutate = (fn: (l: RoleLayout) => RoleLayout) => setEdit((cur) => (cur ? fn(cur) : cur));
  const roleLabel = (roles.data ?? []).find((r) => r.code === role)?.label ?? role;
  const q = query.trim();
  const libScreens = state.library.screens.filter((s) => !q || (s.label ?? s.id).includes(q));
  const libWidgets = state.library.widgets.filter((w) => !q || (w.label ?? w.id).includes(q));
  const itemCount = edit.menu.reduce((n, g) => n + g.items.length, 0);
  const sel = selected && edit.menu[selected.group]?.items[selected.item]
    ? { g: selected.group, i: selected.item, item: edit.menu[selected.group].items[selected.item] }
    : null;
  const selScreen = sel ? screensById.get(sel.item.screen) : undefined;
  const SelIcon = selScreen ? iconFor(selScreen.icon) : null;

  return (
    <div dir="rtl" className="flex h-full flex-col bg-background">
      {/* Top bar */}
      <div className="flex items-center gap-3 border-b border-border bg-card px-4 py-2.5">
        <LayoutGrid className="size-5 text-primary" />
        <span className="text-base font-bold">استوديو التخطيط</span>
        <div className="flex items-center gap-1.5 rounded-lg border border-border bg-background px-2 py-1">
          <Store className="size-3.5 text-muted-foreground" />
          <select value={activity} onChange={(e) => setActivity(e.target.value)}
                  className="bg-transparent text-sm outline-none">
            {(activities.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.label ?? a.id}</option>)}
          </select>
        </div>
        <div className="h-5 w-px bg-border" />
        <div className="flex rounded-full border border-border bg-background p-0.5">
          {(roles.data ?? []).map((r) => (
            <button key={r.code} type="button" onClick={() => setRole(r.code)}
                    className={`rounded-full px-3 py-1 text-sm ${role === r.code ? "bg-primary font-semibold text-primary-foreground" : "text-muted-foreground"}`}>
              {r.label}
            </button>
          ))}
        </div>
        <div className="ms-auto flex items-center gap-2">
          {dirty
            ? <span className="flex items-center gap-1 text-[12px] font-semibold text-amber-700"><span className="size-1.5 rounded-full bg-amber-500" />مسودة غير منشورة</span>
            : state.published
              ? <span className="flex items-center gap-1 text-[12px] font-semibold text-emerald-700"><span className="size-1.5 rounded-full bg-emerald-500" />منشور</span>
              : null}
          <button type="button" onClick={() => setPreview(!preview)}
                  className="flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 text-sm">
            <Eye className="size-4" /> معاينة
          </button>
          <button type="button" disabled={!dirty || save.isPending} onClick={() => save.mutate()}
                  className="flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 text-sm disabled:opacity-40">
            <Check className="size-4" /> حفظ المسودة
          </button>
          <button type="button" disabled={!state.draft || publish.isPending} onClick={() => publish.mutate()}
                  className="flex items-center gap-1.5 rounded-full bg-primary px-4 py-1.5 text-sm font-semibold text-primary-foreground disabled:opacity-40">
            <UploadCloud className="size-4" /> نشر
          </button>
          <button type="button" disabled={reset.isPending || (!state.draft && !state.published)}
                  onClick={() => reset.mutate()} title="عودة لتخطيط الملف"
                  className="rounded-full border border-border p-2 text-muted-foreground disabled:opacity-40">
            <RotateCcw className="size-4" />
          </button>
        </div>
      </div>

      <div className="flex min-h-0 flex-1">
        {/* Right: the library */}
        <div className="w-64 shrink-0 overflow-y-auto border-s border-border bg-card p-4">
          <div className="mb-4 flex items-center gap-2 rounded-full border border-border bg-background px-3 py-1.5">
            <Search className="size-3.5 text-muted-foreground" />
            <input value={query} onChange={(e) => setQuery(e.target.value)}
                   placeholder="ابحث عن شاشة أو ودجة…"
                   className="w-full bg-transparent text-[13px] outline-none" />
          </div>
          <div className="mb-1 text-[12px] font-semibold text-muted-foreground">الشاشات</div>
          <div className="mb-4 flex flex-col gap-1">
            {libScreens.map((s) => {
              const Ico = iconFor(s.icon);
              const inMenu = edit.menu.some((g) => g.items.some((i) => i.screen === s.id));
              return (
                <div key={s.id}
                     className={`flex items-center gap-2 rounded-lg border px-2.5 py-2 text-[13px] ${inMenu ? "border-primary/30 bg-primary/5" : "border-border bg-background"}`}>
                  <GripVertical className="size-3.5 text-muted-foreground/50" />
                  <Ico className="size-4 text-muted-foreground" />
                  <span className="truncate">{s.label ?? s.id}</span>
                </div>
              );
            })}
          </div>
          <div className="mb-1 text-[12px] font-semibold text-muted-foreground">الودجات</div>
          <div className="grid grid-cols-2 gap-2">
            {libWidgets.map((w) => {
              const Ico = iconFor(w.icon);
              return (
                <div key={w.id}
                     className="flex flex-col items-center gap-1.5 rounded-xl border border-border bg-background px-2 py-3 text-center text-[12px]">
                  <Ico className="size-4 text-muted-foreground" />
                  <span className="leading-tight">{w.label ?? w.id}</span>
                </div>
              );
            })}
          </div>
        </div>

        {/* Middle: the live preview */}
        <div className="flex-1 overflow-y-auto bg-[#f4efe8] p-6">
          <div className="mx-auto max-w-3xl">
            <div className="mb-3 flex items-center justify-between">
              <span className="text-[12px] text-muted-foreground">معاينة حية — كما يراها {roleLabel}</span>
              <span className="flex items-center gap-1 rounded-full border border-border bg-card px-2 py-0.5 text-[11px] text-muted-foreground">
                <Monitor className="size-3" />
                <select value={zoom} onChange={(e) => setZoom(Number(e.target.value))}
                        className="bg-transparent outline-none">
                  {[100, 75, 50].map((z) => <option key={z} value={z}>{z}%</option>)}
                </select>
              </span>
            </div>

            <div style={{ zoom: zoom / 100 }}
                 className="flex min-h-[560px] overflow-hidden rounded-2xl border border-border bg-[#fbf8f3] shadow-md">
              {/* The app's sidebar as the role sees it */}
              <div className="flex w-64 shrink-0 flex-col bg-sidebar p-4 text-sidebar-foreground">
                <div className="mb-5 flex items-center gap-2 px-1">
                  <Store className="size-4" />
                  <span className="text-sm font-bold">{(user as { workspace_name?: string })?.workspace_name ?? "متجري"}</span>
                </div>
                {shown.menu.map((g, gi) => (
                  <div key={g.id} className="mb-3">
                    <div className="group mb-1 flex items-center gap-1 px-1 text-[11px] font-semibold text-sidebar-foreground/50">
                      <GripVertical className="size-3" />
                      <input value={g.label} disabled={preview}
                             onChange={(e) => mutate((l) => E.renameGroup(l, gi, e.target.value))}
                             className="w-full bg-transparent outline-none" />
                      {!preview && (
                        <span className="hidden shrink-0 group-hover:flex">
                          <IconBtn title="أعلى" onClick={() => mutate((l) => E.moveGroup(l, gi, -1))}><ArrowUp className="size-3" /></IconBtn>
                          <IconBtn title="أسفل" onClick={() => mutate((l) => E.moveGroup(l, gi, 1))}><ArrowDown className="size-3" /></IconBtn>
                          <IconBtn title="حذف المجموعة" danger onClick={() => { mutate((l) => E.removeGroup(l, gi)); setSelected(null); }}><Trash2 className="size-3" /></IconBtn>
                        </span>
                      )}
                    </div>
                    <div className={`rounded-xl p-1 ${!preview && selected?.group === gi ? "outline-dashed outline-2 outline-primary/70" : ""}`}>
                      {g.items.map((it, ii) => {
                        const s = screensById.get(it.screen);
                        const Ico = iconFor(s?.icon);
                        const isSel = sel?.g === gi && sel?.i === ii;
                        return (
                          <div key={it.screen}
                               onClick={() => !preview && setSelected({ group: gi, item: ii })}
                               className={`group mb-0.5 flex cursor-pointer items-center gap-2.5 rounded-lg px-3 py-2 text-[13px] ${isSel ? "bg-primary/20 font-semibold outline-dashed outline-2 outline-primary" : "text-sidebar-foreground/85 hover:bg-black/10"}`}>
                            <Ico className="size-4 shrink-0" />
                            <span className="truncate">{it.label ?? s?.label ?? it.screen}</span>
                            {!preview && (
                              <span className="ms-auto hidden shrink-0 group-hover:flex">
                                <IconBtn title="أعلى" onClick={() => mutate((l) => E.moveItem(l, gi, ii, -1))}><ArrowUp className="size-3" /></IconBtn>
                                <IconBtn title="أسفل" onClick={() => mutate((l) => E.moveItem(l, gi, ii, 1))}><ArrowDown className="size-3" /></IconBtn>
                                <IconBtn title="إزالة" danger onClick={() => { mutate((l) => E.removeItem(l, gi, ii)); if (isSel) setSelected(null); }}><Trash2 className="size-3" /></IconBtn>
                              </span>
                            )}
                          </div>
                        );
                      })}
                      {!preview && (
                        <select value="" onChange={(e) => e.target.value && mutate((l) => E.addItem(l, gi, e.target.value))}
                                className="mt-1 w-full rounded-lg border border-dashed border-sidebar-foreground/30 bg-transparent px-2 py-1 text-[12px] text-sidebar-foreground/50">
                          <option value="">+ إضافة شاشة…</option>
                          {state.library.screens.filter((s) => !g.items.some((i) => i.screen === s.id))
                            .map((s) => <option key={s.id} value={s.id} className="text-foreground">{s.label ?? s.id}</option>)}
                        </select>
                      )}
                    </div>
                  </div>
                ))}
                {!preview && (
                  <button type="button" onClick={() => mutate((l) => E.addGroup(l, "مجموعة جديدة"))}
                          className="mt-auto flex items-center justify-center gap-1 rounded-lg border border-dashed border-sidebar-foreground/30 py-2 text-[12px] text-sidebar-foreground/60 hover:bg-black/10">
                    <Plus className="size-3.5" /> أضف مجموعة
                  </button>
                )}
              </div>

              {/* The home screen as the role sees it */}
              <div className="flex-1 p-5">
                <div className="mb-4 flex items-center justify-between">
                  <span className="text-[13px] font-semibold text-muted-foreground">الرئيسية</span>
                  {!preview && (
                    <select value={edit.home ?? ""} title="شاشة البداية"
                            onChange={(e) => mutate((l) => E.setHome(l, e.target.value || undefined))}
                            className="rounded-lg border border-border bg-card px-2 py-1 text-[12px]">
                      <option value="">البداية: الافتراضية</option>
                      {state.library.screens.map((s) => <option key={s.id} value={s.id}>{s.label ?? s.id}</option>)}
                    </select>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-3">
                  {shown.dashboard.map((d, di) => {
                    const w = widgetsById.get(d.id);
                    const Ico = iconFor(w?.icon);
                    return (
                      <div key={d.id} className="group rounded-xl border border-border bg-card p-4 shadow-sm">
                        <div className="flex items-center gap-2 text-[13px] font-semibold">
                          <Ico className="size-4 text-primary" />
                          <span className="truncate">{w?.label ?? d.id}</span>
                          {!preview && (
                            <span className="ms-auto hidden shrink-0 group-hover:flex">
                              <IconBtn title="تقديم" onClick={() => mutate((l) => E.moveWidget(l, di, -1))}><ArrowUp className="size-3" /></IconBtn>
                              <IconBtn title="تأخير" onClick={() => mutate((l) => E.moveWidget(l, di, 1))}><ArrowDown className="size-3" /></IconBtn>
                              <IconBtn title="إزالة" danger onClick={() => mutate((l) => E.removeWidget(l, di))}><Trash2 className="size-3" /></IconBtn>
                            </span>
                          )}
                        </div>
                        {!preview && (
                          <select value={d.size ?? ""} onChange={(e) => mutate((l) => E.setWidgetSize(l, di, e.target.value as "s" | "m" | "l"))}
                                  className="mt-3 w-full rounded-md border border-border bg-background px-1.5 py-1 text-[11px] text-muted-foreground">
                            <option value="">الحجم الافتراضي</option>
                            <option value="s">صغير</option>
                            <option value="m">وسط</option>
                            <option value="l">كبير</option>
                          </select>
                        )}
                      </div>
                    );
                  })}
                  {!preview && (
                    <select value="" onChange={(e) => e.target.value && mutate((l) => E.addWidget(l, e.target.value))}
                            className="flex min-h-20 items-center justify-center rounded-xl border border-dashed border-border bg-transparent px-3 py-4 text-center text-[13px] text-muted-foreground">
                      <option value="">+ أضف ودجة</option>
                      {state.library.widgets.filter((w) => !edit.dashboard.some((d) => d.id === w.id))
                        .map((w) => <option key={w.id} value={w.id}>{w.label ?? w.id}</option>)}
                    </select>
                  )}
                </div>
              </div>
            </div>

            <div className="mt-4 flex justify-center">
              <span className="flex items-center gap-2 rounded-full bg-foreground px-4 py-1.5 text-[12px] text-background">
                <GripVertical className="size-3.5" /> انقر عنصراً لتحريره، والأسهم لإعادة الترتيب
              </span>
            </div>
          </div>
        </div>

        {/* Left: the inspector */}
        <div className="flex w-64 shrink-0 flex-col border-e border-border bg-card">
          {sel && SelIcon ? (
            <>
              <div className="border-b border-border p-4">
                <div className="text-[11px] text-muted-foreground">عنصر القائمة</div>
                <div className="mt-1 flex items-center gap-2 text-sm font-bold">
                  <SelIcon className="size-4 text-primary" />
                  {sel.item.label ?? selScreen?.label ?? sel.item.screen}
                </div>
              </div>
              <div className="flex-1 space-y-4 overflow-y-auto p-4">
                <div>
                  <div className="mb-1 text-[11px] text-muted-foreground">التسمية</div>
                  <input value={sel.item.label ?? ""} placeholder={selScreen?.label ?? sel.item.screen}
                         disabled={preview}
                         onChange={(e) => mutate((l) => ({
                           ...l,
                           menu: l.menu.map((g, gi) => gi === sel.g
                             ? { ...g, items: g.items.map((it, ii) => ii === sel.i ? { ...it, label: e.target.value || undefined } : it) }
                             : g),
                         }))}
                         className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-[13px] outline-none" />
                </div>
                <div>
                  <div className="mb-1 text-[11px] text-muted-foreground">الشاشة</div>
                  <div className="flex items-center justify-between rounded-lg border border-border bg-background px-2.5 py-1.5 text-[13px]">
                    <span dir="ltr">{sel.item.screen}</span>
                    <span className="rounded-full bg-muted px-2 py-0.5 text-[10px] text-muted-foreground">{selScreen?.module ?? "نظام"}</span>
                  </div>
                </div>
                <div>
                  <div className="mb-1 text-[11px] text-muted-foreground">الأيقونة</div>
                  <div className="flex items-center gap-2 rounded-lg border border-border bg-background px-2.5 py-2 text-[12px] text-muted-foreground">
                    <SelIcon className="size-4 text-primary" />
                    من تعريف الشاشة
                  </div>
                </div>
                <div className="rounded-lg bg-muted/50 p-2.5 text-[11px] leading-relaxed text-muted-foreground">
                  التخطيط لكل دور على حدة — هذا الترتيب يخص {roleLabel}. بدّل الدور من الأعلى لتحرير غيره.
                </div>
              </div>
              <div className="flex gap-2 border-t border-border p-3">
                <button type="button" disabled={preview}
                        onClick={() => { mutate((l) => E.removeItem(l, sel.g, sel.i)); setSelected(null); }}
                        className="flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-[13px] text-red-700 disabled:opacity-40">
                  <EyeOff className="size-4" /> إخفاء
                </button>
              </div>
            </>
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center">
              <Copy className="size-5 text-muted-foreground/50" />
              <p className="text-[12px] leading-relaxed text-muted-foreground">
                انقر عنصراً من القائمة في المعاينة لتحرير تسميته، أو أعد ترتيب العناصر بالأسهم.
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Status bar */}
      <div className="flex items-center justify-between border-t border-border bg-card px-4 py-1.5 text-[11px] text-muted-foreground">
        <span>النشر لا يمسّ تخصيصات أصحاب الأنشطة — تسري التغييرات على التخطيط الافتراضي فقط</span>
        <span className="flex items-center gap-1" dir="rtl">
          <LayoutGrid className="size-3" />
          المجموعات: {edit.menu.length} — العناصر: {itemCount} — الوحدات: {edit.dashboard.length}
        </span>
      </div>

      {(save.isError || publish.isError || reset.isError || layout.isError) && (
        <div className="border-t border-destructive/30 bg-destructive/10 px-4 py-2 text-sm text-destructive">
          حدث خطأ أثناء تنفيذ العملية. حاول مرة أخرى.
        </div>
      )}
    </div>
  );
}
