/**
 * Layout Studio (superadmin only): edits an activity's layout per role — menu groups, home
 * screen, dashboard widgets — as a draft, then publishes. Middle: the panel preview. Right:
 * the screen and widget library. Top: activity, roles, draft state, publish/reset.
 */
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Navigate } from "react-router-dom";
import {
  ArrowDown, ArrowUp, Check, Eye, LayoutGrid, Plus, RotateCcw, Trash2, UploadCloud,
} from "lucide-react";
import { useAuth } from "@/stores/auth";
import { layoutStudioApi, type LayoutState } from "./api";
import * as E from "./layoutEdit";
import type { RoleLayout } from "./layoutEdit";

function IconBtn({ title, onClick, children, danger = false }: {
  title: string; onClick: () => void; children: React.ReactNode; danger?: boolean;
}) {
  return (
    <button type="button" title={title} onClick={onClick}
            className={`rounded-md p-1 text-sidebar-foreground/50 hover:bg-accent hover:text-foreground ${danger ? "hover:text-destructive" : ""}`}>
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

  const activities = useQuery({ queryKey: ["layout-studio", "activities"], queryFn: layoutStudioApi.activities });
  const roles = useQuery({ queryKey: ["layout-studio", "roles"], queryFn: layoutStudioApi.roles });
  const layout = useQuery({
    queryKey: ["layout-studio", "layout", activity, role],
    queryFn: () => layoutStudioApi.layout(activity, role),
  });

  // The editor starts from the saved draft, else today's effective layout.
  useEffect(() => {
    if (layout.data) setEdit(E.normalize(layout.data.draft ?? layout.data.effective));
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

  return (
    <div dir="rtl" className="flex h-full flex-col bg-background">
      {/* Top bar */}
      <div className="flex items-center gap-3 border-b border-border px-4 py-2.5">
        <LayoutGrid className="size-5 text-primary" />
        <span className="text-sm font-bold">استوديو التخطيط</span>
        <select value={activity} onChange={(e) => setActivity(e.target.value)}
                className="rounded-lg border border-border bg-card px-2 py-1 text-sm">
          {(activities.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.label ?? a.id}</option>)}
        </select>
        <div className="flex rounded-lg border border-border">
          {(roles.data ?? []).map((r) => (
            <button key={r.code} type="button" onClick={() => setRole(r.code)}
                    className={`px-3 py-1 text-sm ${role === r.code ? "bg-primary text-primary-foreground" : "text-muted-foreground"}`}>
              {r.label}
            </button>
          ))}
        </div>
        {dirty && <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">مسودة</span>}
        {state.published && !dirty && (
          <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">منشور</span>
        )}
        <div className="ms-auto flex items-center gap-2">
          <button type="button" onClick={() => setPreview(!preview)}
                  className="flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-sm">
            <Eye className="size-4" /> معاينة
          </button>
          <button type="button" disabled={!dirty || save.isPending} onClick={() => save.mutate()}
                  className="flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-sm disabled:opacity-40">
            <Check className="size-4" /> حفظ المسودة
          </button>
          <button type="button" disabled={!state.draft || publish.isPending} onClick={() => publish.mutate()}
                  className="flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-sm font-semibold text-primary-foreground disabled:opacity-40">
            <UploadCloud className="size-4" /> نشر
          </button>
          <button type="button" disabled={reset.isPending || (!state.draft && !state.published)}
                  onClick={() => reset.mutate()} title="عودة لتخطيط الملف"
                  className="flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-sm text-muted-foreground disabled:opacity-40">
            <RotateCcw className="size-4" />
          </button>
        </div>
      </div>

      <div className="flex min-h-0 flex-1">
        {/* Middle: the panel preview */}
        <div className="flex-1 overflow-y-auto p-6">
          <div className="mx-auto max-w-md rounded-2xl border border-border bg-sidebar p-3 shadow-sm">
            <div className="mb-3 px-2 text-[11px] font-semibold text-sidebar-foreground/60">
              الشاشة الرئيسية
            </div>
            <select value={edit.home ?? ""} disabled={preview}
                    onChange={(e) => mutate((l) => E.setHome(l, e.target.value || undefined))}
                    className="mb-4 w-full rounded-lg border border-border bg-card px-2 py-1.5 text-sm">
              <option value="">— الافتراضية —</option>
              {state.library.screens.map((s) => <option key={s.id} value={s.id}>{s.label ?? s.id}</option>)}
            </select>

            {shown.menu.map((g, gi) => (
              <div key={g.id} className="mb-3 rounded-xl p-1 outline-dashed outline-1 outline-border">
                <div className="mb-1 flex items-center gap-1 px-2 text-[11px] font-semibold text-sidebar-foreground/60">
                  {!preview && (
                    <>
                      <IconBtn title="أعلى" onClick={() => mutate((l) => E.moveGroup(l, gi, -1))}><ArrowUp className="size-3" /></IconBtn>
                      <IconBtn title="أسفل" onClick={() => mutate((l) => E.moveGroup(l, gi, 1))}><ArrowDown className="size-3" /></IconBtn>
                    </>
                  )}
                  <input value={g.label} disabled={preview}
                         onChange={(e) => mutate((l) => E.renameGroup(l, gi, e.target.value))}
                         className="w-full bg-transparent text-[11px] font-semibold outline-none" />
                  {!preview && (
                    <IconBtn title="حذف المجموعة" danger onClick={() => mutate((l) => E.removeGroup(l, gi))}>
                      <Trash2 className="size-3" />
                    </IconBtn>
                  )}
                </div>
                {g.items.map((it, ii) => (
                  <div key={it.screen}
                       className="mb-0.5 flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13px] text-sidebar-foreground/85">
                    <span className="truncate">{screensById.get(it.screen)?.label ?? it.screen}</span>
                    {!preview && (
                      <span className="ms-auto flex">
                        <IconBtn title="أعلى" onClick={() => mutate((l) => E.moveItem(l, gi, ii, -1))}><ArrowUp className="size-3" /></IconBtn>
                        <IconBtn title="أسفل" onClick={() => mutate((l) => E.moveItem(l, gi, ii, 1))}><ArrowDown className="size-3" /></IconBtn>
                        <IconBtn title="إزالة" danger onClick={() => mutate((l) => E.removeItem(l, gi, ii))}><Trash2 className="size-3" /></IconBtn>
                      </span>
                    )}
                  </div>
                ))}
                {!preview && (
                  <select value="" onChange={(e) => e.target.value && mutate((l) => E.addItem(l, gi, e.target.value))}
                          className="mt-1 w-full rounded-lg border border-dashed border-border bg-transparent px-2 py-1 text-[12px] text-muted-foreground">
                    <option value="">+ إضافة شاشة…</option>
                    {state.library.screens.filter((s) => !g.items.some((i) => i.screen === s.id))
                      .map((s) => <option key={s.id} value={s.id}>{s.label ?? s.id}</option>)}
                  </select>
                )}
              </div>
            ))}
            {!preview && (
              <button type="button" onClick={() => mutate((l) => E.addGroup(l, "مجموعة جديدة"))}
                      className="flex w-full items-center justify-center gap-1 rounded-lg border border-dashed border-border py-2 text-[12px] text-muted-foreground hover:bg-accent">
                <Plus className="size-3.5" /> مجموعة جديدة
              </button>
            )}

            <div className="mt-5 mb-2 px-2 text-[11px] font-semibold text-sidebar-foreground/60">ودجت الرئيسية</div>
            <div className="grid grid-cols-2 gap-2">
              {shown.dashboard.map((d, di) => (
                <div key={d.id} className="rounded-xl border border-border bg-card p-3 text-[12px]">
                  <div className="flex items-center gap-1">
                    <span className="truncate font-medium">{widgetsById.get(d.id)?.label ?? d.id}</span>
                    {!preview && (
                      <span className="ms-auto flex">
                        <IconBtn title="يمين" onClick={() => mutate((l) => E.moveWidget(l, di, -1))}><ArrowUp className="size-3" /></IconBtn>
                        <IconBtn title="يسار" onClick={() => mutate((l) => E.moveWidget(l, di, 1))}><ArrowDown className="size-3" /></IconBtn>
                        <IconBtn title="إزالة" danger onClick={() => mutate((l) => E.removeWidget(l, di))}><Trash2 className="size-3" /></IconBtn>
                      </span>
                    )}
                  </div>
                  {!preview && (
                    <select value={d.size ?? ""} onChange={(e) => mutate((l) => E.setWidgetSize(l, di, e.target.value as "s" | "m" | "l"))}
                            className="mt-2 w-full rounded-md border border-border bg-transparent px-1 py-0.5 text-[11px]">
                      <option value="">الحجم الافتراضي</option>
                      <option value="s">صغير</option>
                      <option value="m">وسط</option>
                      <option value="l">كبير</option>
                    </select>
                  )}
                </div>
              ))}
            </div>
            {!preview && (
              <select value="" onChange={(e) => e.target.value && mutate((l) => E.addWidget(l, e.target.value))}
                      className="mt-2 w-full rounded-lg border border-dashed border-border bg-transparent px-2 py-1.5 text-[12px] text-muted-foreground">
                <option value="">+ إضافة ودجت…</option>
                {state.library.widgets.filter((w) => !edit.dashboard.some((d) => d.id === w.id))
                  .map((w) => <option key={w.id} value={w.id}>{w.label ?? w.id}</option>)}
              </select>
            )}
          </div>
        </div>

        {/* Right: the library */}
        <div className="w-64 overflow-y-auto border-s border-border p-4">
          <div className="mb-2 text-[11px] font-semibold text-muted-foreground">المكتبة</div>
          <div className="mb-3">
            <div className="mb-1 text-[11px] text-muted-foreground/70">الشاشات ({state.library.screens.length})</div>
            {state.library.screens.map((s) => (
              <div key={s.id} className="rounded-lg px-2 py-1.5 text-[12px] text-foreground/80">{s.label ?? s.id}</div>
            ))}
          </div>
          <div>
            <div className="mb-1 text-[11px] text-muted-foreground/70">الودجت ({state.library.widgets.length})</div>
            {state.library.widgets.map((w) => (
              <div key={w.id} className="rounded-lg px-2 py-1.5 text-[12px] text-foreground/80">{w.label ?? w.id}</div>
            ))}
          </div>
        </div>
      </div>

      {(save.isError || publish.isError || reset.isError || layout.isError) && (
        <div className="border-t border-destructive/30 bg-destructive/10 px-4 py-2 text-sm text-destructive">
          حدث خطأ أثناء تنفيذ العملية. حاول مرة أخرى.
        </div>
      )}
    </div>
  );
}
