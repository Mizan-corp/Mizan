/**
 * Settings › Business profile (PLAN E1-07, ERP-GAPS G33): what the shop says of itself, in one place:
 * its name and logo, how to reach it, its pages, and its register and tax numbers. The name, phone,
 * address and tax number here are the ones documents print. Each detail has its own switch for the
 * site, off until the owner turns it on (docs/core-site-reflection-scope.md). The tax number is written
 * on the Tax page, and shown here.
 */
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2, Upload } from "lucide-react";
import { Link } from "react-router-dom";
import { Button, Card, ErrorBox, Input } from "@/components/ui";
import { Skeleton } from "@/components/kit/skeleton";
import { Switch } from "@/components/kit/switch";
import { Textarea } from "@/components/kit/textarea";
import { useTranslation } from "@/i18n";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { useTenantNav } from "@app/lib/tenant";
import { NOT_A_PICTURE, opensAsPicture } from "@app/lib/pictures";

type Detail = "name" | "logo" | "phone" | "phone2" | "whatsapp" | "email" | "address" | "map" | "facebook" | "instagram" | "review" | "register" | "tax_number";
type Field = "name" | "name_ar" | "name_en" | "logo_url" | "phone" | "phone2" | "whatsapp" | "greeting_ar" | "greeting_en" | "email" | "address" | "address_en"
  | "map_url" | "facebook" | "instagram" | "review_url" | "commercial_register" | "tax_number";
interface Profile { values: Record<Field, string>; show: Record<Detail, boolean>; site_wears_logo: boolean }

/** What each switch shows: it works only while one of these is written. */
const HOLDS: Record<Detail, Field[]> = {
  name: ["name", "name_ar", "name_en"], logo: ["logo_url"], phone: ["phone"], phone2: ["phone2"], whatsapp: ["whatsapp"], email: ["email"],
  address: ["address", "address_en"], map: ["map_url"], facebook: ["facebook"], instagram: ["instagram"], review: ["review_url"],
  register: ["commercial_register"], tax_number: ["tax_number"],
};

const S = {
  ar: {
    onSite: "اللي تفتحه بيظهر في آخر صفحات موقعك وفي روابط الواتساب والتليفون. اللي كاتبه في الموقع نفسه بيفضل زي ما هو.",
    show: (what: string) => `اعرض ${what} في الموقع`, shown: "ظاهر في الموقع", hidden: "مش ظاهر في الموقع", empty: "اكتبه الأول عشان تقدر تعرضه", noLogo: "ارفعه الأول عشان تقدر تعرضه",
    brand: "الاسم والشعار", reach: "التليفون والواتساب", place: "العنوان", pages: "صفحاتك والتقييم", legal: "السجل والضرائب",
    legalNote: "أي حد يفتح موقعك هيشوف الأرقام دي لو عرضتها.",
    d: { name: "الاسم", logo: "الشعار", phone: "التليفون", phone2: "التليفون التاني", whatsapp: "واتساب", email: "البريد", address: "العنوان", map: "الخريطة",
      facebook: "فيسبوك", instagram: "إنستجرام", review: "رابط التقييم", register: "السجل التجاري", tax_number: "الرقم الضريبي" },
    f: { name: "اسم المحل", name_ar: "الاسم بالعربي", name_en: "الاسم بالإنجليزي", logo_url: "الشعار", phone: "التليفون", phone2: "تليفون تاني", whatsapp: "رقم واتساب",
      greeting_ar: "أول رسالة بالعربي", greeting_en: "أول رسالة بالإنجليزي", email: "البريد الإلكتروني", address: "العنوان", address_en: "العنوان بالإنجليزي",
      map_url: "رابط المحل على خرائط جوجل", facebook: "صفحة فيسبوك", instagram: "حساب إنستجرام", review_url: "رابط تقييم جوجل", commercial_register: "رقم السجل التجاري",
      tax_number: "رقم التسجيل الضريبي" },
    nameHint: "الاسم الأول بيتطبع على المستندات. التانيين لصفحة الدخول والموقع، كل لغة باسمها.",
    greetingHint: "بتتكتب للعميل جاهزة لما يفتح الواتساب من موقعك.", mapHint: "من خرائط جوجل: افتح محلك، «مشاركة»، انسخ الرابط.",
    reviewHint: "من حساب محلك على جوجل: «اطلب مراجعات»، انسخ الرابط.", taxWrite: "اكتبه في «الضريبة والعملة»", taxChange: "غيّره من «الضريبة والعملة»",
    upload: "ارفع الشعار", uploading: "بيترفع…", removeLogo: "شيل الشعار", logoHint: "PNG أو JPG أو WebP، لحد 5 ميجا.",
    logoElsewhere: "الشعار ده رابط من بره ميزان. ارفعه من جهازك عشان تقدر تعرضه في الموقع.",
    wearsLogo: "موقعك ماشي على مظهر مساحة العمل، فالشعار ظاهر فيه. تقدر تغيّر ده من Studio.",
    save: "حفظ", saving: "بيتحفظ…", undo: "تراجع", saved: "اتحفظت.", error: "تعذر تحميل بيانات المحل.", uploadError: "تعذر رفع الشعار. جرّب صورة تانية.", notPicture: NOT_A_PICTURE,
  },
  en: {
    onSite: "What you turn on shows at the bottom of your site's pages and in its WhatsApp and phone links. What you wrote on the site itself stays as it is.",
    show: (what: string) => `Show ${what} on the site`, shown: "On the site", hidden: "Not on the site", empty: "Write it first to be able to show it", noLogo: "Upload it first to be able to show it",
    brand: "Name and logo", reach: "Phone and WhatsApp", place: "Address", pages: "Your pages and reviews", legal: "Register and tax",
    legalNote: "Everyone who opens your site will see these numbers if you show them.",
    d: { name: "Name", logo: "Logo", phone: "Phone", phone2: "Second phone", whatsapp: "WhatsApp", email: "Email", address: "Address", map: "Map",
      facebook: "Facebook", instagram: "Instagram", review: "Review link", register: "Commercial register", tax_number: "Tax number" },
    f: { name: "Shop name", name_ar: "Name in Arabic", name_en: "Name in English", logo_url: "Logo", phone: "Phone", phone2: "Second phone", whatsapp: "WhatsApp number",
      greeting_ar: "First message in Arabic", greeting_en: "First message in English", email: "Email", address: "Address", address_en: "Address in English",
      map_url: "The shop's Google Maps link", facebook: "Facebook page", instagram: "Instagram account", review_url: "Google review link", commercial_register: "Commercial register number",
      tax_number: "Tax registration number" },
    nameHint: "The first name is printed on documents. The other two are for the sign-in page and the site, each language with its own.",
    greetingHint: "It's written for the customer when they open WhatsApp from your site.", mapHint: "In Google Maps: open your shop, Share, copy the link.",
    reviewHint: "In your shop's Google profile: Ask for reviews, copy the link.", taxWrite: "Write it in “Tax and currency”", taxChange: "Change it in “Tax and currency”",
    upload: "Upload the logo", uploading: "Uploading…", removeLogo: "Remove the logo", logoHint: "PNG, JPG or WebP, up to 5 MB.",
    logoElsewhere: "This logo is a link outside Mizan. Upload it from your device to be able to show it on the site.",
    wearsLogo: "Your site follows the workspace's look, so it already shows the logo. You can change that in Studio.",
    save: "Save", saving: "Saving…", undo: "Undo", saved: "Saved.", error: "Couldn't load the business profile.", uploadError: "Couldn't upload the logo. Try another image.", notPicture: "This file isn’t a picture, even if its name says so. Choose one that opens on your device: PNG, JPG or WebP.",
  },
};

const LTR = new Set<Field>(["name_en", "phone", "phone2", "whatsapp", "greeting_en", "email", "address_en", "map_url", "facebook", "instagram", "review_url", "commercial_register"]);

export default function BusinessProfile({ onDirty }: { onDirty?: (dirty: boolean) => void }) {
  const { locale } = useTranslation();
  const lang = locale === "en" ? "en" : "ar";
  const s = S[lang];
  const base = useId();
  const { tenantTo } = useTenantNav();
  const qc = useQueryClient();
  const setTenant = useAuth((st) => st.setTenant);
  const q = useQuery({ queryKey: ["business-profile"], queryFn: () => api.get<Profile>("/settings/business-profile") });
  const [values, setValues] = useState<Partial<Record<Field, string>>>({});
  const [show, setShow] = useState<Partial<Record<Detail, boolean>>>({});
  const [saved, setSaved] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const dirty = Object.keys(values).length + Object.keys(show).length > 0;
  useEffect(() => { onDirty?.(dirty); }, [dirty, onDirty]);

  const refresh = async (data: Profile) => {
    qc.setQueryData(["business-profile"], data);
    // The name and logo of the shell and the sign-in page, and the details the other settings read.
    void qc.invalidateQueries({ queryKey: ["settings"] });
    void qc.invalidateQueries({ queryKey: ["settings-pages"] }); // what is still missing
    const me = await api.get<{ tenant?: Parameters<typeof setTenant>[0] }>("/auth/me").catch(() => null);
    if (me?.tenant) setTenant(me.tenant);
  };
  const save = useMutation({
    mutationFn: () => api.put<Profile>(`/settings/business-profile?lang=${lang}`, { values, show }),
    onSuccess: async (data) => { setValues({}); setShow({}); setSaved(true); await refresh(data); },
  });
  const upload = useMutation({
    mutationFn: async (image: File) => {
      if (!(await opensAsPicture(image))) throw new Error(s.notPicture);
      const form = new FormData();
      form.append("file", image);
      return api.postForm<{ logo_url: string }>("/settings/upload-logo", form);
    },
    onSuccess: async ({ logo_url }) => { if (q.data) await refresh({ ...q.data, values: { ...q.data.values, logo_url } }); },
    onSettled: () => { if (file.current) file.current.value = ""; },
  });

  if (q.isPending) return <div className="space-y-4" aria-busy="true"><Skeleton className="h-10 w-48" /><Skeleton className="h-64 w-full" /></div>;
  if (q.isError) return <ErrorBox message={s.error} onRetry={() => q.refetch()} />;
  const data = q.data;
  const valueOf = (f: Field) => values[f] ?? data.values[f] ?? "";
  const written = (d: Detail, v = valueOf) => d === "logo" ? v("logo_url").startsWith("/uploads/") : HOLDS[d].some((f) => v(f).trim());
  const on = (d: Detail) => written(d) && (show[d] ?? data.show[d]);

  const change = (f: Field, value: string) => {
    setSaved(false);
    save.reset();
    const next = { ...values, [f]: value };
    if (value === data.values[f]) delete next[f];
    setValues(next);
    // Emptied, its switch goes off for good: another one written there isn't shown until it's turned on.
    const v = (x: Field) => next[x] ?? data.values[x] ?? "";
    for (const d of Object.keys(HOLDS) as Detail[]) if (HOLDS[d].includes(f) && !written(d, v) && on(d)) setShow((o) => ({ ...o, [d]: false }));
  };
  const turn = (d: Detail, value: boolean) => {
    setSaved(false);
    save.reset();
    setShow((o) => { const next = { ...o, [d]: value }; if (value === data.show[d]) delete next[d]; return next; });
  };

  const field = (f: Field, hint?: string, long = false) => {
    const id = `${base}-${f}`;
    const props = { id, value: valueOf(f), dir: LTR.has(f) ? "ltr" as const : undefined, "aria-describedby": hint ? `${id}-hint` : undefined };
    return (
      <div className="min-w-0">
        <label htmlFor={id} className="mb-1 block text-xs font-semibold text-foreground">{s.f[f]}</label>
        {long ? <Textarea {...props} rows={2} maxLength={300} onChange={(e) => change(f, e.target.value)} /> : <Input {...props} onChange={(e) => change(f, e.target.value)} />}
        {hint && <p id={`${id}-hint`} className="m-0 mt-1 text-xs text-muted-foreground">{hint}</p>}
      </div>
    );
  };
  /** One detail: its fields, then its own switch. */
  const detail = (d: Detail, children: ReactNode, forced = false) => {
    const checked = forced || on(d);
    return (
      <div className="flex flex-col gap-3 border-t border-border/60 py-4 first:border-0 first:pt-0 last:pb-0 md:flex-row md:items-start md:justify-between md:gap-6">
        <div className="min-w-0 flex-1 space-y-3">{children}</div>
        <div className="flex shrink-0 items-center gap-2 md:w-44 md:pt-6">
          <Switch checked={checked} disabled={forced || !written(d)} onCheckedChange={(v) => turn(d, v)} aria-label={s.show(s.d[d])} />
          <span className="text-xs text-muted-foreground">{checked ? s.shown : written(d) ? s.hidden : d === "logo" ? s.noLogo : s.empty}</span>
        </div>
      </div>
    );
  };
  const group = (title: string, children: ReactNode, note?: string) => (
    <Card className="p-5 sm:p-6">
      <section aria-label={title}>
        <h2 className="m-0 mb-4 text-base font-semibold text-foreground">{title}</h2>
        {note && <p className="m-0 mb-4 rounded-lg bg-accent p-3 text-xs text-foreground">{note}</p>}
        {children}
      </section>
    </Card>
  );
  const logo = valueOf("logo_url");

  return (
    <form className="max-w-[47.5rem] space-y-5" onSubmit={(e) => { e.preventDefault(); if (dirty) save.mutate(); }}>
      <header>
        <p className="m-0 text-sm text-muted-foreground">{s.onSite}</p>
      </header>

      {group(s.brand, <>
        {detail("name", <>{field("name")}<div className="grid gap-3 sm:grid-cols-2">{field("name_ar")}{field("name_en")}</div>
          <p className="m-0 text-xs text-muted-foreground">{s.nameHint}</p></>)}
        {detail("logo", <div className="flex flex-wrap items-center gap-4">
          {logo ? <img src={logo} alt={s.f.logo_url} className="size-16 rounded-xl border border-border bg-background object-contain p-1" /> : null}
          <div className="min-w-0 space-y-1">
            <input ref={file} id={`${base}-logo`} type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" aria-label={s.upload}
              onChange={(e) => { const image = e.target.files?.[0]; if (image) upload.mutate(image); }} />
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="outline" disabled={upload.isPending} onClick={() => file.current?.click()}><Upload aria-hidden="true" className="size-4" />{upload.isPending ? s.uploading : s.upload}</Button>
              {logo && <Button type="button" variant="ghost" onClick={() => change("logo_url", "")}><Trash2 aria-hidden="true" className="size-4" />{s.removeLogo}</Button>}
            </div>
            <p className="m-0 text-xs text-muted-foreground">{data.site_wears_logo && logo ? s.wearsLogo : logo && !written("logo") ? s.logoElsewhere : s.logoHint}</p>
            {upload.isError && <p role="alert" className="m-0 text-xs text-destructive-ink">{(upload.error as Error).message || s.uploadError}</p>}
          </div>
        </div>, data.site_wears_logo && !!logo)}
      </>)}

      {group(s.reach, <>
        {detail("phone", field("phone"))}
        {detail("phone2", field("phone2"))}
        {detail("whatsapp", <>{field("whatsapp")}<div className="grid gap-3 sm:grid-cols-2">{field("greeting_ar", undefined, true)}{field("greeting_en", undefined, true)}</div>
          <p className="m-0 text-xs text-muted-foreground">{s.greetingHint}</p></>)}
        {detail("email", field("email"))}
      </>)}

      {group(s.place, <>
        {detail("address", <div className="grid gap-3 sm:grid-cols-2">{field("address", undefined, true)}{field("address_en", undefined, true)}</div>)}
        {detail("map", field("map_url", s.mapHint))}
      </>)}

      {group(s.pages, <>
        {detail("facebook", field("facebook"))}
        {detail("instagram", field("instagram"))}
        {detail("review", field("review_url", s.reviewHint))}
      </>)}

      {group(s.legal, <>
        {detail("register", field("commercial_register"))}
        {detail("tax_number", <p className="m-0 text-sm">
          <span className="mb-1 block text-xs font-semibold">{s.f.tax_number}</span>
          {valueOf("tax_number") && <><bdi>{valueOf("tax_number")}</bdi> · </>}
          <Link to={tenantTo("/settings/tax")} className="font-medium text-primary underline underline-offset-4">{valueOf("tax_number") ? s.taxChange : s.taxWrite}</Link>
        </p>)}
      </>, s.legalNote)}

      <div className="sticky bottom-0 z-10 flex flex-wrap items-center gap-3 border-t border-border bg-background py-3">
        <Button type="submit" disabled={!dirty || save.isPending}>{save.isPending ? s.saving : s.save}</Button>
        {dirty && <Button type="button" variant="ghost" onClick={() => { setValues({}); setShow({}); save.reset(); }}>{s.undo}</Button>}
        {saved && !dirty && <p role="status" className="m-0 text-sm text-muted-foreground">{s.saved}</p>}
        {save.isError && <p role="alert" className="m-0 text-sm text-destructive-ink">{(save.error as Error).message}</p>}
      </div>
    </form>
  );
}
