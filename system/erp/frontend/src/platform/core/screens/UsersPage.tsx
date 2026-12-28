import { Fragment, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Plus } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { Badge, Button, Empty, ErrorBox, Input, Modal, Select, Spinner } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import { DiscountLimitsDialog } from "./DiscountLimitsDialog";
import { StopAccessDialog } from "./StopAccess";
import { NewUserBranches, useBranches, UserBranchesDialog, type UserBranchInfo, worksInBranch } from "./UserBranches";
import "./usersStrings";

/** Names come in both languages; name_en is null when there is no English (a role the owner named). */
interface RoleRef { id: string; code: string; name: string; name_en?: string | null }
interface UserRow extends UserBranchInfo {
  id: string; username: string; full_name: string; role: string; is_active: boolean;
  is_manager: boolean; roles?: RoleRef[] | null; acting_role_name?: string | null; acting_role_name_en?: string | null;
  /** The owner's own login in this workspace: its password is managed in the owner panel (#75). */
  owner_account_id?: string | null;
  position_id?: string | null;
  position_name?: string | null;
  position_name_en?: string | null;
}
interface RoleDef extends RoleRef { grants: string[]; standard: boolean }
/** `installed`: its module is installed in this workspace (the dialog lists those, and any held). */
interface PermDef { id: string; name: string; name_en?: string | null; module: string; installed?: boolean }
/** A job title: general, the workspace's activity's, or the workspace's own. Suggests roles. */
interface PositionDef {
  id: string; name: string; name_en?: string | null; activity: string | null; standard: boolean; suggested_role_ids: string[];
}
export default function UsersPage() {
  const qc = useQueryClient();
  const { en, t, tf, named, lang } = useErpText();
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ username: "", full_name: "", password: "", role: "cashier" });
  const [newBranches, setNewBranches] = useState<string[]>([]);
  const [limits, setLimits] = useState(false);
  const [branchesFor, setBranchesFor] = useState<UserRow | null>(null);
  const [permFor, setPermFor] = useState<UserRow | null>(null);
  const [perms, setPerms] = useState<string[]>([]);
  const [isManager, setIsManager] = useState(false);
  const [rolesFor, setRolesFor] = useState<UserRow | null>(null);
  const [roleIds, setRoleIds] = useState<string[]>([]);
  const [activeRoleId, setActiveRoleId] = useState<string | null>(null);
  const [positionId, setPositionId] = useState<string>("");
  const [stopFor, setStopFor] = useState<UserRow | null>(null);
  const [pwFor, setPwFor] = useState<UserRow | null>(null);
  const [newPw, setNewPw] = useState("");

  const list = useQuery({ queryKey: ["users"], queryFn: () => api.get<UserRow[]>("/users", { include_stopped: "true" }) });
  // Permissions are declared by modules; roles are the platform's standard ones plus the workspace's own.
  const catalogue = useQuery({ queryKey: ["authz", "permissions"], queryFn: () => api.get<PermDef[]>("/authz/access/permissions") });
  const roles = useQuery({ queryKey: ["authz", "roles"], queryFn: () => api.get<RoleDef[]>("/authz/access/roles") });
  const positions = useQuery({ queryKey: ["authz", "positions"], queryFn: () => api.get<PositionDef[]>("/authz/access/positions") });

  const branches = useBranches();
  const newGrants = roles.data?.find((r) => r.standard && r.code === form.role)?.grants ?? [];
  // With one branch the server gives it by itself; with several the owner chooses (#171).
  const chooses = (branches.data?.length ?? 0) > 1;
  const branchMissing = chooses && worksInBranch(newGrants) && !newBranches.length;
  const ready = !!form.username && !!form.password && !!form.full_name && !branchMissing;

  const create = useMutation({
    mutationFn: () => api.post("/users", chooses ? { ...form, warehouse_ids: newBranches } : form),
    onSuccess: () => { setCreating(false); setNewBranches([]); setForm({ username: "", full_name: "", password: "", role: "cashier" }); qc.invalidateQueries({ queryKey: ["users"] }); },
  });

  const savePerms = useMutation({
    mutationFn: () => api.put(`/permissions/${permFor!.id}`, { permissions: perms, is_manager: isManager }),
    onSuccess: () => { setPermFor(null); qc.invalidateQueries({ queryKey: ["users"] }); qc.invalidateQueries({ queryKey: ["authz"] }); },
  });

  const loadPerms = useMutation({
    mutationFn: (u: UserRow) => api.get<{ permissions: string[]; is_manager: boolean }>(`/permissions/${u.id}`),
    onSuccess: (res) => { setPerms(res.permissions); setIsManager(res.is_manager); },
  });

  const loadRoles = useMutation({
    mutationFn: (u: UserRow) => api.get<{ roles: RoleDef[]; active_role_id: string | null }>(`/authz/access/users/${u.id}/roles`),
    onSuccess: (res) => { setRoleIds(res.roles.map((r) => r.id)); setActiveRoleId(res.active_role_id); },
  });

  const saveRoles = useMutation({
    mutationFn: async () => {
      await api.put(`/authz/access/users/${rolesFor!.id}/position`, { position_id: positionId || null });
      return api.put(`/authz/access/users/${rolesFor!.id}/roles`, {
        role_ids: roleIds,
        active_role_id: activeRoleId && roleIds.includes(activeRoleId) ? activeRoleId : null,
      });
    },
    onSuccess: () => { setRolesFor(null); qc.invalidateQueries({ queryKey: ["users"] }); },
  });

  const resetPw = useMutation({
    mutationFn: () => api.post(`/users/${pwFor!.id}/reset-password`, { new_password: newPw }),
    onSuccess: () => { setPwFor(null); setNewPw(""); },
  });

  const letBackIn = useMutation({
    mutationFn: (u: UserRow) => api.put(`/users/${u.id}/access`, { active: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }),
  });

  function openPerms(u: UserRow) {
    setPermFor(u);
    setPerms([]);
    loadPerms.mutate(u);
  }

  function openRoles(u: UserRow) {
    setRolesFor(u);
    setRoleIds([]);
    setActiveRoleId(null);
    setPositionId(u.position_id ?? "");
    loadRoles.mutate(u);
  }

  /** Picking a position pre-ticks the roles it suggests (they can still be changed). */
  function pickPosition(id: string) {
    setPositionId(id);
    const suggested = positions.data?.find((p) => p.id === id)?.suggested_role_ids ?? [];
    if (suggested.length) setRoleIds((s) => [...new Set([...s, ...suggested])]);
  }

  const roleLabel = (code: string) => {
    const r = roles.data?.find((x) => x.code === code && x.standard);
    return r ? named(r.name, r.name_en) : code;
  };
  /** A name from the server in the screen's language, marked when it is the owner's Arabic. */
  const shown = (text: string) => <span lang={lang(text)}>{text}</span>;
  const permCount = (n: number) => tf(n === 1 && en ? "صلاحية واحدة" : "{n} صلاحية", { n });

  // The installed modules' permissions; any the role holds from a module that isn't installed is
  // listed apart, so saving never drops it unseen.
  const held = new Set(perms);
  const listed = (catalogue.data ?? []).filter((p) => p.installed !== false);
  const apart = (catalogue.data ?? []).filter((p) => p.installed === false && held.has(p.id));
  const permBox = (p: PermDef) => (
    <label key={p.id} className={`flex cursor-pointer items-center gap-2 rounded-lg border p-2.5 text-sm transition-colors ${perms.includes(p.id) ? "border-primary bg-primary/10 font-bold text-primary" : "border-line hover:bg-secondary/40"}`}>
      <input
        type="checkbox"
        checked={perms.includes(p.id)}
        onChange={(e) => setPerms((s) => e.target.checked ? [...s, p.id] : s.filter((x) => x !== p.id))}
      />
      {shown(named(p.name, p.name_en))}
    </label>
  );

  const branchCell = (u: UserRow) =>
    u.needs_branch ? <Badge tone="warning">{t("بدون فرع")}</Badge> : (
      <span className="line-clamp-1 text-muted">
        {u.all_branches ? t("كل الفروع") : u.branches?.length
          ? u.branches.map((b, i) => <Fragment key={b.id}>{i > 0 && t("، ")}{shown(b.name)}</Fragment>)
          : "—"}
      </span>
    );
  const me = useAuth((s) => s.user?.id);
  const sells = (u: UserRow) => (u.roles ?? []).some((r) => roles.data?.find((x) => x.id === r.id)?.grants.includes("pos"));
  const stuck = (list.data ?? []).filter((u) => u.needs_branch);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <h1 className="text-2xl font-semibold tracking-tight">{t("المستخدمون والصلاحيات")}</h1>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => setLimits(true)}>{t("أقصى خصم")}</Button>
          <Button onClick={() => setCreating(true)}><Plus size={16} /> {t("مستخدم جديد")}</Button>
        </div>
      </div>

      {stuck.length > 0 && (
        <p role="status" className="rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm text-warning-ink">
          {tf("بلا فرع ولا يستطيعون البيع أو العمل على المخزون: {names}. اضغط «الفروع» في سطر كل منهم.",
            { names: stuck.map((u) => `\u2068${u.full_name}\u2069`).join(t("، ")) })}
        </p>
      )}

      {letBackIn.isError && <ErrorBox message={(letBackIn.error as Error).message} />}

      {list.isLoading ? (
        <div className="flex flex-col gap-2" aria-busy="true" aria-label={t("جارٍ التحميل")}>
            <Skeleton className="h-10 w-full" />
            {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
          </div>
      ) : list.isError ? (
        <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
      ) : !list.data?.length ? (
        <Empty text={t("لا يوجد مستخدمون")} />
      ) : (
        <div className="overflow-x-auto">
          {/* Up to a small laptop each user is a card (the row is a grid), with every button in view; from
              1400px up, a table. */}
          <table className="block w-full text-sm min-[1400px]:table">
            <thead className="hidden min-[1400px]:table-header-group">
              <tr className="border-b border-line text-xs text-muted">
                <th className="p-3 text-start">{t("اسم المستخدم")}</th>
                <th className="p-3 text-start">{t("الاسم")}</th>
                <th className="hidden p-3 text-start 2xl:table-cell">{t("المسمى الوظيفي")}</th>
                <th className="hidden p-3 text-start min-[1400px]:table-cell">{t("الدور الحالي")}</th>
                <th className="hidden p-3 text-start 2xl:table-cell">{t("الأدوار المسندة")}</th>
                <th className="hidden p-3 text-start min-[1400px]:table-cell">{t("الفروع")}</th>
                <th className="p-3 text-start">{t("الحالة")}</th>
                <th className="p-3 text-start"></th>
              </tr>
            </thead>
            <tbody className="block min-[1400px]:table-row-group">
              {list.data.map((u) => (
                <tr key={u.id} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1.5 border-b border-line/60 px-1 py-3 last:border-0 hover:bg-elevated min-[1400px]:table-row min-[1400px]:p-0">
                  <td className="col-start-1 truncate font-bold min-[1400px]:p-3"><bdi dir="ltr">{u.username}</bdi></td>
                  <td className="col-start-1 truncate min-[1400px]:w-full min-[1400px]:max-w-0 min-[1400px]:p-3">{u.full_name}</td>
                  <td className="hidden p-3 text-muted 2xl:table-cell">{u.position_name ? shown(named(u.position_name, u.position_name_en)) : "—"}</td>
                  <td className="col-start-1 min-[1400px]:p-3">
                    <Badge tone="brand">{shown(u.acting_role_name ? named(u.acting_role_name, u.acting_role_name_en) : roleLabel(u.role))}</Badge>
                  </td>
                  <td className="hidden p-3 text-muted 2xl:table-cell">
                    <span className="line-clamp-1">
                      {u.roles?.length
                        ? u.roles.map((r, i) => <Fragment key={r.id}>{i > 0 && t("، ")}{shown(named(r.name, r.name_en))}</Fragment>)
                        : "—"}
                    </span>
                  </td>
                  <td className="col-start-1 min-[1400px]:min-w-36 min-[1400px]:p-3">{branchCell(u)}</td>
                  <td className="col-start-2 row-start-1 min-[1400px]:p-3"><Badge tone={u.is_active ? "success" : "muted"}>{u.is_active ? t("نشط") : t("موقوف")}</Badge></td>
                  <td className="col-span-2 pt-1 min-[1400px]:p-3">
                    {!u.is_active ? (
                      <Button variant="outline" disabled={letBackIn.isPending} onClick={() => letBackIn.mutate(u)}>
                        {letBackIn.isPending && letBackIn.variables?.id === u.id ? <Spinner /> : t("رجّع دخوله")}
                      </Button>
                    ) : (
                    <div className="flex flex-wrap gap-1 min-[1400px]:flex-nowrap">
                      <Button variant="outline" onClick={() => openRoles(u)}>{t("الأدوار")}</Button>
                      <Button variant="outline" onClick={() => openPerms(u)}>{t("الصلاحيات")}</Button>
                      <Button variant="outline" onClick={() => setBranchesFor(u)}>{t("الفروع")}</Button>
                      {u.owner_account_id ? (
                        <span
                          className="rounded-md p-2 text-muted/50"
                          title={t("كلمة مرور المالك تُغيَّر من لوحة المالك")}
                          aria-label={t("كلمة مرور المالك تُغيَّر من لوحة المالك")}
                        >
                          <KeyRound size={16} />
                        </span>
                      ) : (
                        <button
                          className="rounded-md p-2 text-muted hover:bg-elevated hover:text-ink"
                          onClick={() => { setPwFor(u); setNewPw(""); }}
                          aria-label={t("كلمة مرور جديدة")}
                        >
                          <KeyRound size={16} />
                        </button>
                      )}
                      {!u.owner_account_id && u.id !== me && (
                        <Button variant="outline" className="whitespace-nowrap" onClick={() => setStopFor(u)}>{t("وقّف دخوله")}</Button>
                      )}
                    </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal open={creating} onClose={() => setCreating(false)} title={t("مستخدم جديد")}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!create.isPending && ready) create.mutate();
          }}
          className="flex flex-col gap-3"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="new-user-username" className="mb-1 block text-sm font-medium">{t("اسم المستخدم *")}</label>
              <Input id="new-user-username" autoFocus dir="ltr" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />
            </div>
            <div>
              <label htmlFor="new-user-full-name" className="mb-1 block text-sm font-medium">{t("الاسم الكامل *")}</label>
              <Input id="new-user-full-name" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="new-user-password" className="mb-1 block text-sm font-medium">{t("كلمة المرور *")}</label>
              <Input id="new-user-password" type="password" dir="ltr" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
            </div>
            <div>
              <label htmlFor="new-user-role" className="mb-1 block text-sm font-medium">{t("الدور")}</label>
              <Select id="new-user-role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                {(roles.data ?? []).filter((r) => r.standard).map((r) => <option key={r.code} value={r.code}>{named(r.name, r.name_en)}</option>)}
              </Select>
            </div>
          </div>
          {branches.data && roles.data && <NewUserBranches branches={branches.data} grants={newGrants} value={newBranches} onChange={setNewBranches} />}
          {create.isError && <ErrorBox message={(create.error as Error).message} />}
          <Button type="submit" className="w-full h-10 font-bold" disabled={create.isPending || !ready}>
            {create.isPending ? <Spinner /> : t("إنشاء المستخدم")}
          </Button>
        </form>
      </Modal>

      <Modal open={!!permFor} onClose={() => setPermFor(null)} title={tf("صلاحيات — {name}", { name: permFor?.full_name ?? "" })} wide>
        <div className="flex flex-col gap-6">
          <p className="text-sm text-muted-foreground">
            {t("صلاحيات الدور الذي يعمل به المستخدم الآن. إذا اختلفت عن دوره القياسي يُنشأ له دور خاص به بهذه الصلاحيات بالضبط.")}
          </p>
          {loadPerms.isPending || catalogue.isLoading ? (
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3" aria-busy="true">
              {Array.from({ length: 9 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}
            </div>
          ) : loadPerms.isError || catalogue.isError ? (
            <ErrorBox message={((loadPerms.error ?? catalogue.error) as Error).message} />
          ) : (
            <>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">{listed.map(permBox)}</div>
              {apart.length > 0 && (
                <fieldset className="flex flex-col gap-2 rounded-lg border border-dashed border-line p-3">
                  <legend className="px-1 text-sm font-medium">{t("مُسندة من وحدات غير مثبتة")}</legend>
                  <p className="text-xs text-muted-foreground">{t("الدور يملك هذه الصلاحيات ووحداتها غير مثبتة في المنشأة. أزل علامة أي منها لسحبها.")}</p>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">{apart.map(permBox)}</div>
                </fieldset>
              )}
            </>
          )}
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={isManager} onChange={(e) => setIsManager(e.target.checked)} />
            {t("مدير (يعتمد المرتجعات والخصومات)")}
          </label>
          {savePerms.isError && <ErrorBox message={(savePerms.error as Error).message} />}
          <Button className="w-full h-10 font-bold" disabled={savePerms.isPending || loadPerms.isPending || !perms.length} onClick={() => savePerms.mutate()}>
            {savePerms.isPending ? <Spinner /> : t("حفظ الصلاحيات")}
          </Button>
        </div>
      </Modal>

      <Modal open={!!rolesFor} onClose={() => setRolesFor(null)} title={tf("الأدوار — {name}", { name: rolesFor?.full_name ?? "" })} wide>
        <div className="flex flex-col gap-4">
          <div>
            <label htmlFor="user-position" className="mb-1 block text-sm font-medium">{t("المسمى الوظيفي")}</label>
            <Select id="user-position" value={positionId} onChange={(e) => pickPosition(e.target.value)} disabled={positions.isLoading}>
              <option value="">{t("— بدون مسمى —")}</option>
              {positions.data?.some((p) => p.standard && p.activity !== "general") && (
                <optgroup label={t("خاصة بنشاط المنشأة")}>
                  {positions.data.filter((p) => p.standard && p.activity !== "general").map((p) => <option key={p.id} value={p.id}>{named(p.name, p.name_en)}</option>)}
                </optgroup>
              )}
              <optgroup label={t("عامة")}>
                {positions.data?.filter((p) => p.standard && p.activity === "general").map((p) => <option key={p.id} value={p.id}>{named(p.name, p.name_en)}</option>)}
              </optgroup>
              {positions.data?.some((p) => !p.standard) && (
                <optgroup label={t("مسميات المنشأة")}>
                  {positions.data.filter((p) => !p.standard).map((p) => <option key={p.id} value={p.id} lang={lang(named(p.name, p.name_en))}>{named(p.name, p.name_en)}</option>)}
                </optgroup>
              )}
            </Select>
            <p className="mt-1 text-xs text-muted">{t("المسمى يقترح الأدوار المناسبة فقط؛ الأدوار وحدها تحدد الصلاحيات.")}</p>
          </div>
          <p className="text-sm text-muted-foreground">
            {t("يعمل المستخدم بدور واحد في كل مرة، ويبدّل بين أدواره من القائمة العلوية. لا يمكنك إسناد دور يتجاوز صلاحيات دورك الحالي.")}
          </p>
          {loadRoles.isPending || roles.isLoading ? (
            <div className="flex flex-col gap-2" aria-busy="true">
              {Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-11 w-full" />)}
            </div>
          ) : loadRoles.isError || roles.isError ? (
            <ErrorBox message={((loadRoles.error ?? roles.error) as Error).message} />
          ) : (
            <div className="flex max-h-[50vh] flex-col gap-2 overflow-y-auto">
              {(roles.data ?? []).map((r) => {
                const on = roleIds.includes(r.id);
                return (
                  <div key={r.id} className={`flex items-center gap-3 rounded-lg border p-2.5 text-sm ${on ? "border-primary bg-primary/10" : "border-line"}`}>
                    <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                      <input
                        type="checkbox"
                        checked={on}
                        onChange={(e) => setRoleIds((s) => e.target.checked ? [...s, r.id] : s.filter((x) => x !== r.id))}
                      />
                      <span className={`truncate ${on ? "font-bold text-primary" : ""}`} lang={lang(named(r.name, r.name_en))}>{named(r.name, r.name_en)}</span>
                      {!r.standard && <Badge tone="muted">{t("خاص بالمنشأة")}</Badge>}
                      <span className="num text-xs text-muted">{permCount(r.grants.length)}</span>
                    </label>
                    {on && (
                      <label className="flex shrink-0 cursor-pointer items-center gap-1 text-xs text-muted">
                        <input type="radio" name="active-role" checked={activeRoleId === r.id} onChange={() => setActiveRoleId(r.id)} />
                        {t("الدور الحالي")}
                      </label>
                    )}
                  </div>
                );
              })}
            </div>
          )}
          {saveRoles.isError && <ErrorBox message={(saveRoles.error as Error).message} />}
          <Button className="w-full h-10 font-bold" disabled={saveRoles.isPending || loadRoles.isPending || !roleIds.length} onClick={() => saveRoles.mutate()}>
            {saveRoles.isPending ? <Spinner /> : t("حفظ الأدوار")}
          </Button>
        </div>
      </Modal>

      {limits && <DiscountLimitsDialog onClose={() => setLimits(false)} />}

      {stopFor && <StopAccessDialog user={stopFor} sells={sells(stopFor)} onClose={() => setStopFor(null)} />}

      {branchesFor && <UserBranchesDialog user={branchesFor} onClose={() => setBranchesFor(null)} />}

      <Modal open={!!pwFor} onClose={() => setPwFor(null)} title={tf("كلمة مرور جديدة — {name}", { name: pwFor?.username ?? "" })}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!resetPw.isPending && newPw) resetPw.mutate();
          }}
          className="flex flex-col gap-3"
        >
          <div>
            <label htmlFor="new-password" className="mb-1 block text-sm font-medium">{t("كلمة المرور الجديدة")}</label>
            <Input id="new-password" autoFocus type="password" dir="ltr" value={newPw} onChange={(e) => setNewPw(e.target.value)} />
          </div>
          {resetPw.isError && <ErrorBox message={(resetPw.error as Error).message} />}
          <Button type="submit" className="w-full h-10 font-bold" disabled={resetPw.isPending || !newPw}>
            {resetPw.isPending ? <Spinner /> : t("تعيين كلمة المرور")}
          </Button>
        </form>
      </Modal>
    </div>
  );
}
