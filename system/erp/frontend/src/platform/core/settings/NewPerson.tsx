import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { Button } from "@/components/kit/button";
import { Switch } from "@/components/kit/switch";
import { Editor } from "@app/framework/settings/Editor";
import { EDGE, FIELD, SWITCH } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { Chips } from "./Chips";
import { EveryBranch } from "./EveryBranch";
import { HELP, managerSays, SHORTEST_NAME, SHORTEST_PASSWORD, STAFF } from "./parts";
import type { Shop } from "./Staff";
import { manages, told, worksInBranch } from "./work";

/** The field the server refused, when it named one of the form's. */
const fieldOf = (e: unknown) => {
  const field = e instanceof ApiError ? (e.body as { field?: string } | undefined)?.field : undefined;
  return field === "username" || field === "password" ? field : undefined;
};

/** Someone new, in one sheet: who they are, how they sign in, what they do and where. */
export function NewPerson({ shop, open, onClose }: { shop: Shop; open: boolean; onClose: () => void }) {
  const { t } = useErpText();
  return <Editor title={t("موظف جديد")} open={open} onClose={onClose}><Form shop={shop} onDone={onClose} /></Editor>;
}

function Form({ shop, onDone }: { shop: Shop; onDone: () => void }) {
  const { t, named, en } = useErpText();
  const { tenantTo } = useTenantNav();
  const nav = useNavigate();
  const qc = useQueryClient();
  const id = useId();
  const reaches = useAuth((s) => !!s.user?.all_branches);
  const roles = shop.roles.filter((r) => r.standard && r.here && r.may_give);
  const [form, setForm] = useState({ full_name: "", username: "", password: "", role: roles.find((r) => r.code === "cashier")?.code ?? roles[0]?.code ?? "" });
  // Someone who works in one branch only adds people to it.
  const places = shop.branches.filter((b) => b.mine !== false);
  const [branches, setBranches] = useState<string[]>(!reaches && places.length === 1 ? [places[0].id] : []);
  const [every, setEvery] = useState(false);
  const [manager, setManager] = useState(true);
  const [tried, setTried] = useState(false);
  const role = roles.find((r) => r.code === form.role);
  // With one branch the server gives it by itself; with several someone chooses, and everyone starts on their own.
  const chooses = shop.branches.length > 1, managing = !!role && manages({ permissions: role.grants, is_manager: false }, shop.permissions);
  const all = chooses && every && managing && reaches, needs = chooses && !all && !!role && (!reaches || worksInBranch(role.grants));
  const as = role && told(role, !chooses || all);
  // The role that promises everything comes with the «مدير» switch on: without it, it takes nothing out of its own safe.
  const boss = role?.code === "admin";
  const signIn = form.username.trim();
  const taken = shop.people.some((p) => p.username.toLowerCase() === signIn.toLowerCase());
  const wrong = {
    full_name: form.full_name.trim() ? "" : t("اكتب اسمه."),
    username: !signIn ? t("اكتب الاسم اللي هيدخل بيه.") : signIn.length < SHORTEST_NAME ? t("3 حروف على الأقل.") : taken ? t("الاسم ده مستخدم. اختار اسم تاني.") : "",
    password: form.password.length < SHORTEST_PASSWORD ? t("8 حروف أو أرقام على الأقل.") : "",
    branches: needs && !branches.length ? t("اختار فرع واحد على الأقل: من غيره مش هيقدر يبيع ولا يفتح وردية.") : "",
  };
  const add = useMutation({
    mutationFn: (person: object) => api.post<{ id: string }>("/users", person),
    onSuccess: async (made) => {
      await qc.invalidateQueries();
      onDone();
      nav(tenantTo(`${STAFF}/${made.id}`));
    },
    onError: (e) => { const at = fieldOf(e); if (at) document.getElementById(`${id}-${at}`)?.focus(); },
  });
  // What only the server knows (a password everyone uses) is said at its field too, until something is typed.
  const refused = fieldOf(add.error);
  const reason = (key: keyof typeof wrong) => (tried && wrong[key]) || (refused === key ? (add.error as Error).message : "");
  const why = (key: keyof typeof wrong) => reason(key) && <p id={`${id}-${key}-why`} role="alert" className="mt-1.5 text-[13px] text-destructive-ink">{reason(key)}</p>;
  const field = (key: "full_name" | "username" | "password", label: string, more: React.ComponentProps<"input"> = {}) => (
    <div>
      <label htmlFor={`${id}-${key}`} className="mb-1.5 block text-sm font-medium">{label}</label>
      <input id={`${id}-${key}`} autoComplete="off" maxLength={key === "password" ? 128 : 64} value={form[key]} onChange={(e) => { setForm({ ...form, [key]: e.target.value }); if (add.isError) add.reset(); }}
        aria-invalid={reason(key) ? true : undefined} aria-describedby={reason(key) ? `${id}-${key}-why` : undefined} {...more} className={cn(FIELD, "h-11 md:h-10", more.className)} />
      {why(key)}
    </div>
  );
  return (
    <form noValidate className="space-y-4" onSubmit={(e) => {
      e.preventDefault();
      setTried(true);
      const first = (Object.keys(wrong) as (keyof typeof wrong)[]).find((k) => wrong[k]);
      if (first) document.getElementById(`${id}-${first}`)?.focus();
      else if (!add.isPending) add.mutate({ full_name: form.full_name.trim(), username: signIn, password: form.password, role: form.role, ...(boss && { is_manager: manager }), ...(chooses && (all ? { all_branches: true } : { warehouse_ids: branches })) });
    }}>
      <div className="grid gap-4 sm:grid-cols-2">
        {field("full_name", t("الاسم"), { autoFocus: true, dir: "auto" })}
        {field("username", t("اسم الدخول"), { dir: "ltr", autoCapitalize: "none", spellCheck: false, className: "rtl:text-right" })}
      </div>
      <div>
        {field("password", t("كلمة سر يبدأ بيها"), { dir: "ltr", autoCapitalize: "none", spellCheck: false, className: "rtl:text-right" })}
        {!reason("password") && <p className="mt-1.5 text-[13px] text-muted-foreground">{t("بتقولها له عشان يدخل. 8 حروف أو أرقام على الأقل.")}</p>}
      </div>
      <div>
        <label htmlFor={`${id}-role`} className="mb-1.5 block text-sm font-medium">{t("الدور")}</label>
        <select id={`${id}-role`} value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} className={cn(FIELD, "h-11 md:h-10")}>
          {roles.map((r) => { const x = r === role ? as! : told(r, chooses ? null : true); return <option key={r.code} value={r.code}>{named(x.name, x.name_en)}</option>; })}
        </select>
        {as && <p className="mt-1.5 text-[13px] text-muted-foreground">{en ? as.about_en : as.about}</p>}
      </div>
      {chooses && (
        <div id={`${id}-branches`} tabIndex={-1} role="group" aria-labelledby={`${id}-where`} className="outline-none">
          <p id={`${id}-where`} className="mb-1.5 text-sm font-medium">{t("بيشتغل فين")}</p>
          <div className="space-y-2.5">
            {managing && reaches && <EveryBranch permissions={role.grants} checked={every} onChange={setEvery} />}
            {!all && <Chips options={places} value={branches} onChange={setBranches} />}
          </div>
          {why("branches")}
        </div>
      )}
      {boss && (
        <div className={cn("flex items-center justify-between gap-5 rounded-lg border px-3.5 py-2.5 text-sm", EDGE)}>
          <div className="min-w-0"><p id={`${id}-manager`} className="font-medium">{t("مدير")}</p><p id={`${id}-manager-says`} className={HELP}>{t(managerSays(role!.grants))}</p></div>
          <Switch aria-labelledby={`${id}-manager`} aria-describedby={`${id}-manager-says`} checked={manager} className={SWITCH} onCheckedChange={setManager} />
        </div>
      )}
      {add.isError && !refused && <p role="alert" className="text-[13px] text-destructive-ink">{(add.error as Error).message || t("ماتضافش. جرّب تاني.")}</p>}
      <div className="flex gap-2 pt-1">
        <Button type="submit" className="h-11 px-7 max-sm:flex-1 md:h-10 md:px-5" disabled={add.isPending}>{t(add.isPending ? "بنضيفه…" : "ضيفه")}</Button>
        <Button type="button" variant="outline" className="h-11 bg-card px-6 max-sm:flex-1 md:h-10 md:px-4" onClick={onDone}>{t("إلغاء")}</Button>
      </div>
    </form>
  );
}
