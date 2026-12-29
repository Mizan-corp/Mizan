// The staff's sign-in page: which of its three looks, its words, colour and picture.
import { useEffect, useId, useRef, useState } from "react";
import { Link, useHref } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ExternalLink, Image as ImageIcon, Trash2, Upload } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { api } from "@/lib/api";
import { businessName } from "@/lib/businessName";
import { Button, Card, ErrorBox, Input, Spinner, useToast } from "@/components/ui";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { coloursOf, lookOf, tooLight } from "@app/platform/core/components/signin/looks";
import { COLOURS, peopleHere } from "@app/platform/core/components/signin/people";
import { SignInLooks } from "./SignInLooks";
import "./settingsStrings";

interface SignIn {
  store_name?: string;
  company_name_ar?: string;
  company_name_en?: string;
  logo_url?: string;
  login_title?: string;
  login_subtitle?: string;
  login_cover_url?: string;
  login_support_contact?: string;
  theme_primary?: string;
  login_show_powered_by?: string;
  login_look?: string;
}
type Text = "login_title" | "login_subtitle" | "login_support_contact";

const COLOR_PRESETS = [
  { label: "عنابي ميزان", value: "#651E2C" },
  { label: "أزرق سماوي", value: "#00A8E8" },
  { label: "كحلي كلاسيكي", value: "#1E3A8A" },
  { label: "زمردي غامق", value: "#134E4A" },
  { label: "عنبري ملكي", value: "#78350F" },
  { label: "رمادي فحمي", value: "#1E293B" },
];

export default function SignInSettings({ onDirty }: { onDirty?: (dirty: boolean) => void }) {
  const { t, locale } = useErpText();
  const { tenantTo } = useTenantNav();
  const base = useId();
  const qc = useQueryClient();
  const { toast } = useToast();
  const tenant = useAuth((s) => s.tenant);
  const user = useAuth((s) => s.user);
  const q = useQuery({ queryKey: ["settings"], queryFn: () => api.get<SignIn>("/settings") });

  const [changes, setChanges] = useState<SignIn>({});
  const dirty = Object.keys(changes).length > 0;
  useEffect(() => { onDirty?.(dirty); }, [dirty, onDirty]);
  const form: SignIn = { ...q.data, ...changes };
  const change = (more: SignIn) => setChanges((old) => ({ ...old, ...more }));
  const save = useMutation({
    mutationFn: (sent: SignIn) => api.put("/settings", sent),
    onSuccess: async (_, sent) => {
      toast("success", t("اتحفظ"));
      await qc.invalidateQueries({ queryKey: ["settings"] });
      // What was changed while it was saving is still to be saved.
      setChanges((now) => Object.fromEntries(Object.entries(now).filter(([key, value]) => value !== sent[key as keyof SignIn])));
    },
  });

  const picture = useRef<HTMLInputElement>(null);
  const upload = useMutation({
    mutationFn: (file: File) => {
      const data = new FormData();
      data.append("file", file);
      return api.postForm<{ cover_url: string }>("/settings/upload-cover", data);
    },
    onSuccess: ({ cover_url }) => change({ login_cover_url: cover_url }),
    onSettled: () => { if (picture.current) picture.current.value = ""; },
  });

  const address = useHref(tenant?.slug ? `/c/${tenant.slug}/login` : "/login");
  // What the sign-in page in this language will read (lib/businessName), so the preview can't show a
  // name the page won't.
  const name = businessName(form, form.store_name || tenant?.name, locale !== "en");

  if (q.isPending) return <Skeleton className="h-96 w-full" aria-busy="true" aria-label={t("جارٍ التحميل")} />;
  if (q.isError) return <ErrorBox message={(q.error as Error).message} onRetry={() => q.refetch()} />;

  const color = form.theme_primary || "#651E2C";
  const look = lookOf(form.login_look);
  const shop = {
    name: name || t("ميزان"), logo: form.logo_url, cover: form.login_cover_url, title: form.login_title, subtitle: form.login_subtitle,
    support: form.login_support_contact, credited: form.login_show_powered_by !== "false",
    colours: coloursOf(form.theme_primary, tenant?.theme?.colors?.light?.primary),
  };
  // Who the names' picture shows: this device's own, or at least whoever is looking.
  const here = peopleHere(tenant?.id);
  const people = here.length || !user ? here : [{ username: user.username, name: user.full_name || user.username, role: user.acting_role?.name ?? "", role_en: user.acting_role?.name_en ?? undefined, colour: COLOURS[0] }];
  const LABEL = "block text-sm font-medium text-foreground";
  const text = (key: Text, label: string, placeholder: string, hint?: string) => (
    <div className="space-y-1.5">
      <label htmlFor={`${base}-${key}`} className={LABEL}>{label}</label>
      <Input id={`${base}-${key}`} dir="auto" value={form[key] ?? ""} placeholder={placeholder} aria-describedby={hint && `${base}-${key}-hint`}
        onChange={(e) => change({ [key]: e.target.value })} />
      {hint && <p id={`${base}-${key}-hint`} className="text-[13px] text-muted-foreground">{hint}</p>}
    </div>
  );

  return (
    <div className="space-y-6">
      <Card className="space-y-5 rounded-2xl border border-border bg-card p-5">
        <SignInLooks value={look} onChange={(login_look) => change({ login_look })} shop={shop} people={people} />
        <p className="text-sm text-muted-foreground">
          {t("اسم المحل وشعاره في صفحة الدخول من بيانات المحل.")}{" "}
          <Link to={tenantTo("/settings/shop")} className="font-medium text-primary underline underline-offset-4">{t("افتح بيانات المحل")}</Link>
        </p>
        {text("login_title", t("عنوان الصفحة"), t("مثال: أهلًا بيكم في محل النور"), t("لو سبته فاضي مش هيظهر."))}
        {text("login_subtitle", t("السطر اللي تحته"), t("مثال: اكتب اسمك وكلمة السر عشان تبدأ"))}
        {text("login_support_contact", t("مين يساعد لو حد مش عارف يدخل"), t("مثال: كلّم أحمد على 01001234567"), t("بيظهر تحت خانات الدخول."))}

        {look === "card" && <div className="space-y-2">
          <p id={`${base}-picture`} className={LABEL}>{t("الصورة اللي ورا الكارت")}</p>
          <div className="flex flex-wrap items-center gap-3">
            {form.login_cover_url
              ? <img src={form.login_cover_url} alt={t("الصورة اللي ورا الكارت")} className="h-16 w-24 rounded-xl border border-border object-cover" />
              : <span className="grid h-16 w-24 place-items-center rounded-xl border border-dashed border-border bg-background text-muted-foreground"><ImageIcon className="size-6 opacity-40" aria-hidden /></span>}
            <input ref={picture} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" aria-labelledby={`${base}-picture`}
              onChange={(e) => { const file = e.target.files?.[0]; if (file) upload.mutate(file); }} />
            <Button type="button" variant="outline" disabled={upload.isPending} onClick={() => picture.current?.click()}>
              {upload.isPending ? <Spinner className="size-4" /> : <Upload className="size-4" aria-hidden />}{t("ارفع صورة")}
            </Button>
            {form.login_cover_url && (
              <Button type="button" variant="ghost" onClick={() => change({ login_cover_url: "" })}><Trash2 className="size-4" aria-hidden />{t("شيل الصورة")}</Button>
            )}
          </div>
          {upload.isError && <p role="alert" className="text-[13px] text-destructive-ink">{(upload.error as Error).message || t("الصورة ماترفعتش. جرّب صورة تانية.")}</p>}
          {!form.login_cover_url && <p className="text-[13px] text-muted-foreground">{t("من غير صورة، الخلفية بتبقى بلون المحل.")}</p>}
        </div>}

        <fieldset className="space-y-2">
          <legend className={LABEL}>{t("لون صفحة الدخول")}</legend>
          <div className="flex flex-wrap items-center gap-2">
            {COLOR_PRESETS.map((preset) => {
              const chosen = color.toLowerCase() === preset.value.toLowerCase();
              return (
                <button key={preset.value} type="button" aria-pressed={chosen} onClick={() => change({ theme_primary: preset.value })}
                  className={`flex min-h-11 items-center gap-1.5 rounded-xl border px-3 text-[13px] ${chosen ? "border-primary bg-secondary/50 font-medium ring-1 ring-primary" : "border-border bg-card hover:bg-background"}`}>
                  <span className="size-3.5 rounded-full border border-black/10" style={{ backgroundColor: preset.value }} aria-hidden />
                  {t(preset.label)}
                  {chosen && <Check className="size-3 text-primary" aria-hidden />}
                </button>
              );
            })}
            <input type="color" aria-label={t("لون تاني")} value={/^#[0-9a-f]{6}$/i.test(color) ? color : "#651E2C"} onChange={(e) => change({ theme_primary: e.target.value })}
              className="h-11 w-12 cursor-pointer rounded-lg border border-border bg-transparent p-0.5" />
          </div>
          {look === "card" && !form.login_cover_url && tooLight(color) && <p role="status" className="text-[13px] text-muted-foreground">{t("اللون ده فاتح على خلفية الكارت، فهتفضل عنابي. الزرار هياخد لونك.")}</p>}
        </fieldset>

        <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm text-foreground">
          <input type="checkbox" checked={shop.credited} onChange={(e) => change({ login_show_powered_by: e.target.checked ? "true" : "false" })} className="size-4 accent-primary" />
          {t("اكتب «يعمل على ميزان» تحت الصفحة")}
        </label>

        {save.isError && <ErrorBox message={(save.error as Error).message} />}
        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-4">
          <Button disabled={!dirty || save.isPending} onClick={() => save.mutate(changes)}>{save.isPending ? <Spinner /> : t("احفظ صفحة الدخول")}</Button>
          {dirty && <Button variant="ghost" onClick={() => setChanges({})}>{t("تراجع")}</Button>}
          <a href={address} target="_blank" rel="noreferrer" className="ms-auto inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-primary hover:underline">
            {t("افتح صفحة الدخول")}<ExternalLink className="size-3.5" aria-hidden />
          </a>
        </div>
      </Card>
    </div>
  );
}
