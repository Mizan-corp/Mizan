/**
 * Layout Studio (owner panel → workspace settings): the owner arranges each role's menu,
 * home screen and dashboard as an autosaved draft, then publishes it to their team. Right:
 * the screen and widget library. Middle: a live preview of the app as the role sees it.
 * Left: the inspector for the selected item, including which roles show it. Top: the
 * workspace, roles, draft state and publish. Matches the approved mockup.
 */
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import {
  ArrowDown, ArrowRight, ArrowUp, Check, Copy, Eye, GripVertical, LayoutGrid, Monitor,
  Plus, Search, Store, Trash2, UploadCloud,
} from "lucide-react";
import { toast } from "sonner";
import { iconFor } from "./icons";
import { layoutApi, type LayoutState } from "./api";
import * as E from "./layoutEdit";
import type { RoleLayout } from "./layoutEdit";

const MAROON = "#651e2c";
const DARK = "#35151d";
const CREAM = "#faf6f0";
const CANVAS = "#c6c0bc";
const CARD_BORDER = "#ece5d8";
const INK = "#33272a";

/** Sample figures so the preview reads like the real home screen (the mockup's own numbers). */
const WIDGET_SAMPLES: Record<string, { value: string; caption?: string }> = {
  "مبيعات اليوم": { value: "12,480 ج.م" },
  "حالة الوردية": { value: "مفتوحة", caption: "منذ 8:02" },
  "أصناف منخفضة": { value: "7 أصناف" },
  "اتجاه المبيعات": { value: "+8.4%", caption: "هذا الأسبوع" },
};

const ICON_CHOICES = ["ShoppingCart", "Receipt", "Store", "Package", "Users", "ChartColumn"];

function IconBtn({ title, onClick, children, danger = false }: {
  title: string; onClick: () => void; children: React.ReactNode; danger?: boolean;
}) {
  return (
    <button type="button" title={title} onClick={(e) => { e.stopPropagation(); onClick(); }}
            className={`rounded-md p-1 text-current opacity-50 hover:bg-black/10 hover:opacity-100 ${danger ? "hover:text-red-300" : ""}`}>
      {children}
    </button>
  );
}

export default function LayoutStudioPage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const [role, setRole] = useState("");
  const [edit, setEdit] = useState<RoleLayout | null>(null);
  const [editRole, setEditRole] = useState<string | null>(null);
  const [preview, setPreview] = useState(false);
  const [zoom, setZoom] = useState(75);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<{ group: number; item: number } | null>(null);

  const roles = useQuery({ queryKey: ["ws-layout", id, "roles"], queryFn: () => layoutApi.roles(id) });
  const roleCodes = useMemo(() => (roles.data ?? []).map((r) => r.code), [roles.data]);
  const activeRole = role || (roleCodes.includes("cashier") ? "cashier" : roleCodes[0] || "");

  const states = useQueries({
    queries: roleCodes.map((code) => ({
      queryKey: ["ws-layout", id, code],
      queryFn: () => layoutApi.state(id, code),
    })),
  });
  const state: LayoutState | undefined = states[roleCodes.indexOf(activeRole)]?.data;

  // The editor starts from the saved draft, else today's effective layout (per role switch).
  useEffect(() => {
    if (state && editRole !== activeRole) {
      setEdit(E.normalize(state.draft ?? state.effective));
      setEditRole(activeRole);
      setSelected(null);
    }
  }, [state, activeRole, editRole]);

  const dirty = useMemo(
    () => Boolean(edit && state && !E.sameLayout(edit, E.normalize(state.draft ?? state.effective))),
    [edit, state],
  );

  // Autosave: every edit becomes the workspace's draft a beat later; nothing is live until نشر.
  const save = useMutation({
    mutationFn: ({ roleCode, layout }: { roleCode: string; layout: RoleLayout }) =>
      layoutApi.saveDraft(id, roleCode, E.toPayload(layout)),
    onSuccess: (data, vars) => qc.setQueryData(["ws-layout", id, vars.roleCode], data),
    onError: () => toast.error("تعذّر حفظ المسودة — حاول مرة أخرى"),
  });
  useEffect(() => {
    if (!dirty || !edit || !activeRole || save.isPending) return;
    const t = setTimeout(() => save.mutate({ roleCode: activeRole, layout: edit }), 800);
    return () => clearTimeout(t);
  }, [dirty, edit, activeRole, save]);

  const publish = useMutation({
    mutationFn: () => layoutApi.publish(id, activeRole),
    onSuccess: (data) => {
      qc.setQueryData(["ws-layout", id, activeRole], data);
      toast.success("نُشر التخطيط — يراه فريقك الآن");
    },
    onError: () => toast.error("تعذّر النشر — حاول مرة أخرى"),
  });

  // "يظهر للأدوار": add/remove the selected screen in another role's draft.
  const setPresence = useMutation({
    mutationFn: async ({ roleCode, screen, groupId, add }: { roleCode: string; screen: string; groupId: string; add: boolean }) => {
      const st = qc.getQueryData<LayoutState>(["ws-layout", id, roleCode]) ?? (await layoutApi.state(id, roleCode));
      let base = E.normalize(st.draft ?? st.effective);
      if (!add) {
        base = { ...base, menu: base.menu.map((g) => ({ ...g, items: g.items.filter((i) => i.screen !== screen) })) };
      } else {
        if (base.menu.some((g) => g.items.some((i) => i.screen === screen))) return null;
        const gi = base.menu.findIndex((g) => g.id === groupId);
        base = gi >= 0
          ? E.addItem(base, gi, screen)
          : base.menu.length
            ? E.addItem(base, 0, screen)
            : { ...base, menu: [{ id: "main", label: "رئيسي", items: [{ screen }] }] };
      }
      return layoutApi.saveDraft(id, roleCode, E.toPayload(base));
    },
    onSuccess: (data, vars) => {
      if (data) qc.setQueryData(["ws-layout", id, vars.roleCode], data);
    },
    onError: () => toast.error("تعذّر تحديث الدور — قد تحتاج القائمة شاشة واحدة على الأقل"),
  });

  if (roles.isPending || !state || !edit) {
    return <div dir="rtl" className="flex h-svh items-center justify-center bg-white text-sm text-neutral-500">…جاري تحميل استوديو التخطيط</div>;
  }

  const screensById = new Map(state.library.screens.map((s) => [s.id, s]));
  const widgetsById = new Map(state.library.widgets.map((w) => [w.id, w]));
  const mutate = (fn: (l: RoleLayout) => RoleLayout) => setEdit((cur) => (cur ? fn(cur) : cur));
  const roleLabel = (roles.data ?? []).find((r) => r.code === activeRole)?.label ?? activeRole;
  const q = query.trim();
  const libScreens = state.library.screens.filter((s) => !q || (s.label ?? s.id).includes(q));
  const libWidgets = state.library.widgets.filter((w) => !q || (w.label ?? w.id).includes(q));
  const itemCount = edit.menu.reduce((n, g) => n + g.items.length, 0);
  const sel = selected && edit.menu[selected.group]?.items[selected.item]
    ? { g: selected.group, i: selected.item, item: edit.menu[selected.group].items[selected.item] }
    : null;
  const selScreen = sel ? screensById.get(sel.item.screen) : undefined;
  const SelIcon = sel && selScreen ? iconFor(sel.item.icon ?? selScreen.icon) : null;

  const hasScreen = (code: string, screen: string) => {
    const st = code === activeRole
      ? { preview: edit }
      : states[roleCodes.indexOf(code)]?.data;
    return !!st && E.normalize(st.preview).menu.some((g) => g.items.some((i) => i.screen === screen));
  };
  const everyoneHas = (screen: string) => roleCodes.every((c) => hasScreen(c, screen));

  const togglePresence = (code: string) => {
    if (!sel) return;
    if (code === activeRole) {
      const found = edit.menu[sel.g]?.items.some((i) => i.screen === sel.item.screen);
      if (found) { mutate((l) => E.removeItem(l, sel.g, sel.i)); setSelected(null); }
      return;
    }
    setPresence.mutate({
      roleCode: code, screen: sel.item.screen,
      groupId: edit.menu[sel.g]?.id ?? "main", add: !hasScreen(code, sel.item.screen),
    });
  };

  const addScreenTo = (screen: string, group: number) => {
    if (edit.menu.some((g) => g.items.some((i) => i.screen === screen))) {
      toast.info("الشاشة موجودة في القائمة بالفعل");
      return;
    }
    mutate((l) => (l.menu.length ? E.addItem(l, Math.min(group, l.menu.length - 1), screen)
      : { ...l, menu: [{ id: "main", label: "رئيسي", items: [{ screen }] }] }));
  };

  const saving = save.isPending;
  const status = saving
    ? { text: "جاري الحفظ…", cls: "text-amber-700", dot: "bg-amber-500" }
    : dirty || state.draft
      ? { text: "مسودة غير منشورة", cls: "text-amber-700", dot: "bg-amber-500" }
      : state.published
        ? { text: "منشور", cls: "text-emerald-700", dot: "bg-emerald-500" }
        : null;

  return (
    <div dir="rtl" className="flex h-svh flex-col bg-white" style={{ color: INK }}>
      {/* Top bar */}
      <div className="flex items-center gap-3 border-b border-neutral-200 px-4 py-2.5">
        <Link to={`/workspaces/${id}`} title="عودة لمساحة العمل" className="text-neutral-500 hover:text-neutral-800">
          <ArrowRight className="size-5" />
        </Link>
        <span className="text-base font-bold">استوديو التخطيط</span>
        <div className="flex items-center gap-1.5 rounded-lg border border-neutral-200 px-2 py-1">
          <Store className="size-3.5 text-neutral-500" />
          <span className="max-w-40 truncate text-sm">{state.workspace.name}</span>
        </div>
        <div className="h-5 w-px bg-neutral-200" />
        <div className="flex max-w-[45vw] overflow-x-auto rounded-full border border-neutral-200 p-0.5">
          {(roles.data ?? []).map((r) => (
            <button key={r.code} type="button" onClick={() => setRole(r.code)}
                    className={`whitespace-nowrap rounded-full px-3 py-1 text-sm ${activeRole === r.code ? "font-semibold text-white" : "text-neutral-500"}`}
                    style={activeRole === r.code ? { background: MAROON } : undefined}>
              {r.label}
            </button>
          ))}
        </div>
        <div className="ms-auto flex items-center gap-2">
          {status && (
            <span className={`flex items-center gap-1 text-[12px] font-semibold ${status.cls}`}>
              <span className={`size-1.5 rounded-full ${status.dot}`} />{status.text}
            </span>
          )}
          <button type="button" onClick={() => setPreview(!preview)}
                  className="flex items-center gap-1.5 rounded-full border border-neutral-200 px-3 py-1.5 text-sm">
            <Eye className="size-4" /> معاينة
          </button>
          <button type="button" disabled={!state.draft || publish.isPending} onClick={() => publish.mutate()}
                  className="flex items-center gap-1.5 rounded-full px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-40"
                  style={{ background: MAROON }}>
            <UploadCloud className="size-4" /> نشر
          </button>
        </div>
      </div>

      <div className="flex min-h-0 flex-1">
        {/* Right: the library */}
        <div className="w-64 shrink-0 overflow-y-auto border-s border-neutral-200 p-4" style={{ background: CREAM }}>
          <div className="mb-4 flex items-center gap-2 rounded-full border border-neutral-200 bg-white px-3 py-1.5">
            <Search className="size-3.5 text-neutral-400" />
            <input value={query} onChange={(e) => setQuery(e.target.value)}
                   placeholder="ابحث عن شاشة أو ودجة…"
                   className="w-full bg-transparent text-[13px] outline-none" />
          </div>
          <div className="mb-1 text-[12px] font-semibold text-neutral-500">الشاشات</div>
          <div className="mb-4 flex flex-col gap-1">
            {libScreens.map((s) => {
              const Ico = iconFor(s.icon);
              const inMenu = edit.menu.some((g) => g.items.some((i) => i.screen === s.id));
              return (
                <button key={s.id} type="button" disabled={preview || inMenu}
                        onClick={() => addScreenTo(s.id, selected?.group ?? 0)}
                        title={inMenu ? "موجودة في القائمة" : "انقر لإضافتها للقائمة"}
                        className={`flex items-center gap-2 rounded-lg border px-2.5 py-2 text-start text-[13px] ${inMenu ? "border-neutral-200 bg-white" : "border-neutral-200 bg-white hover:border-neutral-300"}`}>
                  <GripVertical className="size-3.5 text-neutral-300" />
                  <Ico className="size-4 text-neutral-500" />
                  <span className="truncate">{s.label ?? s.id}</span>
                </button>
              );
            })}
          </div>
          <div className="mb-1 text-[12px] font-semibold text-neutral-500">الودجات</div>
          <div className="grid grid-cols-2 gap-2">
            {libWidgets.map((w) => {
              const Ico = iconFor(w.icon);
              const added = edit.dashboard.some((d) => d.id === w.id);
              return (
                <button key={w.id} type="button" disabled={preview || added}
                        onClick={() => mutate((l) => E.addWidget(l, w.id))}
                        className={`flex flex-col items-center gap-1.5 rounded-xl border border-neutral-200 bg-white px-2 py-3 text-center text-[12px] ${added ? "opacity-50" : "hover:border-neutral-300"}`}>
                  <Ico className="size-4 text-neutral-500" />
                  <span className="leading-tight">{w.label ?? w.id}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Middle: the live preview */}
        <div className="flex-1 overflow-y-auto p-6" style={{ background: CANVAS }}>
          <div className="mx-auto max-w-3xl">
            <div className="mb-3 flex items-center justify-between">
              <span className="text-[12px] text-neutral-600">معاينة حية — كما يراها {roleLabel}</span>
              <span className="flex items-center gap-1 rounded-full border border-neutral-200 bg-white px-2 py-0.5 text-[11px] text-neutral-500">
                <Monitor className="size-3" />
                <select value={zoom} onChange={(e) => setZoom(Number(e.target.value))}
                        className="appearance-none bg-transparent outline-none">
                  {[100, 75, 50].map((z) => <option key={z} value={z}>{z}%</option>)}
                </select>
              </span>
            </div>

            <div style={{ zoom: zoom / 100, background: CREAM }}
                 className="flex min-h-[720px] overflow-hidden rounded-2xl border border-neutral-200 shadow-md">
              {/* The app's sidebar as the role sees it */}
              <div className="flex w-60 shrink-0 flex-col p-4" style={{ background: DARK, color: CREAM }}>
                <div className="mb-5 flex items-center gap-2 px-1">
                  <Store className="size-4" />
                  <span className="truncate text-sm font-bold">{state.workspace.name}</span>
                </div>
                {edit.menu.map((g, gi) => {
                  const groupSel = sel?.g === gi;
                  const dim = sel !== null && !groupSel;
                  return (
                    <div key={g.id} className="mb-3">
                      <div className="group mb-1 flex items-center gap-1 px-1 text-[11px] font-semibold" style={{ color: "rgba(250,246,240,0.45)" }}>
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
                      <div className={`rounded-xl p-1 ${groupSel ? "outline-dashed outline-2" : ""} ${dim ? "opacity-40" : ""}`}
                           style={groupSel ? { outlineColor: "#a46a75" } : undefined}>
                        {g.items.map((it, ii) => {
                          const s = screensById.get(it.screen);
                          const Ico = iconFor(it.icon ?? s?.icon);
                          const isSel = sel?.g === gi && sel?.i === ii;
                          return (
                            <div key={it.screen}
                                 onClick={() => !preview && setSelected({ group: gi, item: ii })}
                                 className="group mb-0.5 flex cursor-pointer items-center gap-2.5 rounded-lg px-3 py-2 text-[13px]"
                                 style={isSel ? { background: MAROON, color: "#fff", fontWeight: 600 } : { color: "rgba(250,246,240,0.85)" }}>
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
                      </div>
                    </div>
                  );
                })}
                {!preview && (
                  <button type="button" onClick={() => mutate((l) => E.addGroup(l, "مجموعة جديدة"))}
                          className="mt-2 flex items-center justify-center gap-1 rounded-lg border border-dashed py-2 text-[12px] hover:bg-white/5"
                          style={{ borderColor: "rgba(250,246,240,0.3)", color: "rgba(250,246,240,0.6)" }}>
                    <Plus className="size-3.5" /> أضف مجموعة
                  </button>
                )}
              </div>

              {/* The home screen as the role sees it */}
              <div className="flex-1 p-5">
                <div className="group mb-4 flex items-center justify-between">
                  <span className="text-[13px] font-semibold text-neutral-500">الرئيسية</span>
                  {!preview && (
                    <select value={edit.home ?? ""} title="شاشة البداية"
                            onChange={(e) => mutate((l) => E.setHome(l, e.target.value || undefined))}
                            className="rounded-lg border border-neutral-200 bg-white px-2 py-1 text-[12px] opacity-0 group-hover:opacity-100">
                      <option value="">البداية: الافتراضية</option>
                      {state.library.screens.map((s) => <option key={s.id} value={s.id}>{s.label ?? s.id}</option>)}
                    </select>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-3">
                  {edit.dashboard.map((d, di) => {
                    const w = widgetsById.get(d.id);
                    const Ico = iconFor(w?.icon);
                    const sample = (w?.label && WIDGET_SAMPLES[w.label]) || undefined;
                    return (
                      <div key={d.id} className="group rounded-xl border bg-white p-4 shadow-sm" style={{ borderColor: CARD_BORDER }}>
                        <div className="flex items-center gap-2 text-[13px] font-semibold">
                          <Ico className="size-4" style={{ color: MAROON }} />
                          <span className="truncate">{w?.label ?? d.id}</span>
                          {!preview && (
                            <span className="ms-auto hidden shrink-0 group-hover:flex">
                              <IconBtn title="تقديم" onClick={() => mutate((l) => E.moveWidget(l, di, -1))}><ArrowUp className="size-3" /></IconBtn>
                              <IconBtn title="تأخير" onClick={() => mutate((l) => E.moveWidget(l, di, 1))}><ArrowDown className="size-3" /></IconBtn>
                              <IconBtn title="إزالة" danger onClick={() => mutate((l) => E.removeWidget(l, di))}><Trash2 className="size-3" /></IconBtn>
                            </span>
                          )}
                        </div>
                        {sample && (
                          <div className="mt-2.5 text-base font-bold">
                            {sample.value}
                            {sample.caption && <span className="text-[11px] font-normal text-neutral-500"> — {sample.caption}</span>}
                          </div>
                        )}
                      </div>
                    );
                  })}
                  {!preview && (
                    <button type="button"
                            onClick={() => {
                              const w = state.library.widgets.find((x) => !edit.dashboard.some((d) => d.id === x.id));
                              if (w) mutate((l) => E.addWidget(l, w.id));
                            }}
                            className="flex min-h-20 items-center justify-center rounded-xl border border-dashed border-neutral-300 text-[13px] text-neutral-400 hover:bg-white/50">
                      + أضف ودجة
                    </button>
                  )}
                </div>
              </div>
            </div>

            <div className="mt-4 flex justify-center">
              <span className="flex items-center gap-2 rounded-full px-4 py-1.5 text-[12px]" style={{ background: "#262222", color: CREAM }}>
                <GripVertical className="size-3.5" /> اسحب لإعادة الترتيب، انقر للتحرير
              </span>
            </div>
          </div>
        </div>

        {/* Left: the inspector */}
        <div className="flex w-64 shrink-0 flex-col border-e border-neutral-200 bg-white">
          {sel && SelIcon ? (
            <>
              <div className="border-b border-neutral-200 p-4">
                <div className="text-[11px] text-neutral-500">عنصر القائمة</div>
                <div className="mt-1 flex items-center gap-2 text-sm font-bold">
                  <SelIcon className="size-4" style={{ color: MAROON }} />
                  {sel.item.label ?? selScreen?.label ?? sel.item.screen}
                </div>
              </div>
              <div className="flex-1 space-y-4 overflow-y-auto p-4">
                <div>
                  <div className="mb-1 text-[11px] text-neutral-500">التسمية</div>
                  <input value={sel.item.label ?? ""} placeholder={selScreen?.label ?? sel.item.screen}
                         disabled={preview}
                         onChange={(e) => mutate((l) => ({
                           ...l,
                           menu: l.menu.map((g, gi) => gi === sel.g
                             ? { ...g, items: g.items.map((it, ii) => ii === sel.i ? { ...it, label: e.target.value || undefined } : it) }
                             : g),
                         }))}
                         className="w-full rounded-lg border border-neutral-200 px-2.5 py-1.5 text-[13px] outline-none" />
                </div>
                <div>
                  <div className="mb-1 text-[11px] text-neutral-500">الشاشة</div>
                  <div className="flex items-center justify-between rounded-lg border border-neutral-200 px-2.5 py-1.5 text-[13px]">
                    <span dir="ltr">{sel.item.screen}</span>
                    <span className="rounded-full bg-neutral-100 px-2 py-0.5 text-[10px] text-neutral-500">{selScreen?.module ?? "نظام"}</span>
                  </div>
                </div>
                <div>
                  <div className="mb-1 text-[11px] text-neutral-500">الأيقونة</div>
                  <div className="flex items-center gap-1.5">
                    {ICON_CHOICES.map((name) => {
                      const Ico = iconFor(name);
                      const on = (sel.item.icon ?? selScreen?.icon) === name;
                      return (
                        <button key={name} type="button" disabled={preview} title={name}
                                onClick={() => mutate((l) => ({
                                  ...l,
                                  menu: l.menu.map((g, gi) => gi === sel.g
                                    ? { ...g, items: g.items.map((it, ii) => ii === sel.i ? { ...it, icon: name } : it) }
                                    : g),
                                }))}
                                className={`rounded-full border p-2 ${on ? "bg-white" : "border-neutral-200 text-neutral-500 hover:border-neutral-300"}`}
                                style={on ? { borderColor: MAROON, color: MAROON, boxShadow: `0 0 0 1px ${MAROON}` } : undefined}>
                          <Ico className="size-4" />
                        </button>
                      );
                    })}
                  </div>
                </div>
                <div>
                  <div className="mb-1 text-[11px] text-neutral-500">يظهر للأدوار</div>
                  <div className="flex flex-col gap-1.5">
                    {(roles.data ?? []).map((r) => {
                      const on = hasScreen(r.code, sel.item.screen);
                      return (
                        <button key={r.code} type="button" disabled={preview || setPresence.isPending || (r.code === activeRole && on && itemCount === 1)}
                                onClick={() => togglePresence(r.code)}
                                className="flex items-center gap-2 text-start text-[13px]">
                          <span className={`flex size-4 items-center justify-center rounded border ${on ? "border-transparent" : "border-neutral-300 bg-white"}`}
                                style={on ? { background: MAROON } : undefined}>
                            {on && <Check className="size-3 text-white" />}
                          </span>
                          <span className={on ? "" : "text-neutral-400 line-through"}>{r.label}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>
              <div className="flex gap-2 border-t border-neutral-200 p-3">
                <button type="button" disabled={preview || setPresence.isPending || everyoneHas(sel.item.screen)}
                        title="نسخ العنصر لكل الأدوار"
                        onClick={() => {
                          for (const c of roleCodes) {
                            if (c !== activeRole && !hasScreen(c, sel.item.screen)) {
                              setPresence.mutate({ roleCode: c, screen: sel.item.screen, groupId: edit.menu[sel.g]?.id ?? "main", add: true });
                            }
                          }
                        }}
                        className="flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-neutral-200 px-3 py-1.5 text-[13px] disabled:opacity-40">
                  <Copy className="size-4" /> نسخ
                </button>
                <button type="button" disabled={preview}
                        onClick={() => { mutate((l) => E.removeItem(l, sel.g, sel.i)); setSelected(null); }}
                        className="flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-neutral-200 px-3 py-1.5 text-[13px] text-red-700 disabled:opacity-40">
                  <Trash2 className="size-4" /> إخفاء
                </button>
              </div>
            </>
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center">
              <Copy className="size-5 text-neutral-300" />
              <p className="text-[12px] leading-relaxed text-neutral-500">
                انقر عنصراً من القائمة في المعاينة لتحرير تسميته، أو أعد ترتيب العناصر بالأسهم.
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Status bar */}
      <div className="flex items-center justify-between border-t border-neutral-200 px-4 py-1.5 text-[11px] text-neutral-500" style={{ background: CREAM }}>
        <span>النشر يحدّث ما يراه فريقك في مساحة العمل هذه فقط</span>
        <span className="flex items-center gap-1">
          <LayoutGrid className="size-3" />
          المجموعات: {edit.menu.length} — العناصر: {itemCount} — الودجات: {edit.dashboard.length}
        </span>
      </div>
    </div>
  );
}
