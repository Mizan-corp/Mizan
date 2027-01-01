// The shop's services with their prices, and the requests visitors sent for them from the website.
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button } from "@/components/ui";
import { buttonVariants } from "@/components/kit/button";
import { api, ApiError } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { useI18nStore } from "@/i18n";
import { SampleTag } from "@app/components/SampleTag";
import { dataLang, erpNamed, useErpText } from "@app/lib/erpStrings";
import { menuLabel, useRoleScreens } from "@app/lib/nav";
import { useIsSample } from "@app/lib/samples";
import { useTenantNav } from "@app/lib/tenant";
import SellServices from "../components/SellServices";
import ServiceForm from "../components/ServiceForm";
import { priceWords, SERVICE_ICONS, type Service } from "../service";

type Enquiry = {
  id: string; reference: string; name: string; phone: string; service_id: string | null; service_name: string;
  service_names?: { name: string; name_en: string } | null; note: string; status: string; source: string; created_at: string | null;
  work_source?: string | null; work_reference?: string | null;
};

// service_name is what the visitor read on the site, in the page's language; the offering's own
// names (when it still exists) let the screen show the service in the ERP's language instead.
export function enquiryServiceLabel(item: Enquiry, locale: string): string {
  const n = item.service_names;
  if (n) {
    const own = locale === "en" ? n.name_en || n.name : n.name || n.name_en;
    if (own) return own;
  }
  return item.service_name;
}

const PANEL = "rounded-2xl border border-border bg-card p-5";

/** The page by its name in the menu, which an activity may change (a clinic's treatments). */
function Title() {
  const { t } = useErpText();
  const locale = useI18nStore((s) => s.locale);
  const screen = useRoleScreens().data?.screens.find((x) => x.id === "helpdesk.catalog");
  return <h1 className="text-2xl font-bold">{screen ? menuLabel(screen, locale) : t("الخدمات")}</h1>;
}

/** What the page says while its setting is off: the website shows none of it, and where to turn it on. */
function CatalogueOff() {
  const { t } = useErpText();
  const { tenantTo } = useTenantNav();
  const mayTurnOn = useAuth((s) => s.can("settings"));
  return (
    <>
      <p className="mt-2 text-muted-foreground">{t("خدماتك مش ظاهرة دلوقتي، لا هنا ولا في موقعك، لأن «اعرض خدماتك وأسعار البداية» مقفول. كلها محفوظة وهترجع لما تشغّله.")}</p>
      {mayTurnOn
        ? <Link to={tenantTo("/settings/services")} className={buttonVariants({ className: "mt-3 pointer-coarse:h-11" })}>{t("افتح إعداد الخدمات")}</Link>
        : <p className="mt-2 font-medium">{t("اطلب من صاحب المحل يشغّله.")}</p>}
    </>
  );
}

export default function HelpdeskPage() {
  const { t, tf } = useErpText();
  const locale = useI18nStore((s) => s.locale);
  const isSample = useIsSample("helpdesk_offerings");
  const canRead = useAuth((s) => s.can("helpdesk:view")), canManage = useAuth((s) => s.can("helpdesk:manage"));
  const identity = useAuth((s) => `${s.user?.id}:${s.user?.acting_role?.id}`), qc = useQueryClient();
  const [editing, setEditing] = useState<Service | null>(null), [notice, setNotice] = useState("");
  const enquiries = useQuery({
    queryKey: ["helpdesk-enquiries", identity], enabled: canRead, retry: false,
    queryFn: () => api.get<{ items: Enquiry[]; limit: number; truncated: boolean; read_only: boolean }>("/helpdesk/enquiries"),
  });
  const services = useQuery({
    queryKey: ["helpdesk-offerings", identity], enabled: canRead, retry: false,
    queryFn: () => api.get<{ items: Service[]; limit: number }>("/helpdesk/offerings"),
  });
  const unsoldKey = ["helpdesk-unsold", identity];
  const reload = () => { void qc.invalidateQueries({ queryKey: ["helpdesk-offerings", identity] }); void qc.invalidateQueries({ queryKey: unsoldKey }); };
  // From its item in Products: that service, open to be changed.
  const [params, setParams] = useSearchParams();
  const wanted = services.data && params.get("open");
  useEffect(() => {
    if (!wanted) return;
    const one = services.data!.items.find((s) => s.id === wanted);
    if (one && canManage) setEditing(one);
    setParams((p) => { p.delete("open"); return p; }, { replace: true });
  }, [wanted]); // eslint-disable-line react-hooks/exhaustive-deps
  const answer = useMutation({
    mutationFn: (v: { id: string; status: "contacted" | "closed" }) => api.patch(`/helpdesk/enquiries/${v.id}/status`, { status: v.status }),
    onSuccess: (_d, v) => {
      setNotice(v.status === "contacted" ? t("تم تسجيل أنه تم التواصل مع صاحب الطلب. لم يُنشأ حجز أو فاتورة.") : t("تم إغلاق الطلب. لم يُنشأ حجز أو فاتورة."));
      qc.invalidateQueries({ queryKey: ["helpdesk-enquiries", identity] });
    },
  });
  const archive = useMutation({
    mutationFn: (item: Service) => api.patch(`/helpdesk/offerings/${item.id}/archive`, { is_active: !item.is_active }),
    onSuccess: (_d, item) => { setNotice(item.is_active ? t("تمت أرشفة الخدمة، وسجلها محفوظ.") : t("رجعت الخدمة إلى القائمة.")); reload(); },
  });

  if (!canRead) return <div role="alert" className="p-6">{t("مالكش صلاحية تشوف الخدمات.")}</div>;
  const items = services.data?.items ?? [];
  const off = services.error instanceof ApiError && services.error.status === 409;
  return (
    <main className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6">
      <header className={PANEL}>
        <Title />
        {off ? <CatalogueOff /> : <p className="mt-2 text-muted-foreground">{t("خدماتك وأسعارها، زي ما بتظهر في موقعك.")}</p>}
      </header>
      {services.isPending && <p role="status">{t("جارٍ تحميل الخدمات...")}</p>}
      {services.isError && !off && (
        <section role="alert" className={PANEL}>
          <h2 className="text-lg font-bold">{t("كتالوج الخدمات غير متاح")}</h2>
          <p className="mt-2">{t("قد تكون الميزة أو الموديول غير مفعّلين، أو لا يملك دورك صلاحية الوصول. لم تُحذف أي بيانات. راجع إعدادات الموديول أو اطلب من المسؤول مراجعتها.")}</p>
          <Button variant="outline" className="mt-3 pointer-coarse:h-11" onClick={() => services.refetch()}>{t("إعادة المحاولة")}</Button>
        </section>
      )}
      {notice && <p role="status" className={PANEL}>{notice}</p>}
      {services.data && <SellServices queryKey={unsoldKey} onSaved={() => setNotice(t("الخدمات بقت على البيع."))} />}
      {services.data && (
        <div className={canManage ? "grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]" : ""}>
          <section className="min-w-0 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-bold">{t("الخدمات المسجلة")}</h2>
              <span className="text-sm text-muted-foreground">{tf("العدد: {n}", { n: items.length })}</span>
            </div>
            {!items.length && (
              <div className="rounded-2xl border border-dashed bg-card p-8">
                <h3 className="font-bold">{t("ابدأ بأول خدمة")}</h3>
                <p className="mt-2 text-muted-foreground">{t("اكتب اسمها ووصفها، واختار سعرها: يبدأ من مبلغ، أو ثابت، أو حسب الحالة.")}</p>
              </div>
            )}
            {items.map((item) => {
              const Icon = SERVICE_ICONS[item.icon]?.icon;
              const description = erpNamed(locale, item.description, item.description_en);
              return (
                <article key={item.id} className={`${PANEL} space-y-3`}>
                  <div className="flex items-start gap-3">
                    {Icon && <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-muted text-muted-foreground"><Icon className="size-5" aria-hidden /></span>}
                    <div className="min-w-0 flex-1">
                      <h3 dir="auto" className="break-words font-bold">{erpNamed(locale, item.name, item.name_en)} <SampleTag show={isSample(item.id)} /></h3>
                      <p className="font-semibold"><bdi>{priceWords(item, { t, tf }, locale)}</bdi></p>
                    </div>
                    {!item.is_active && <Badge>{t("مؤرشفة")}</Badge>}
                  </div>
                  {description && <p dir="auto" lang={dataLang(locale, description)} className="whitespace-pre-wrap break-words text-sm text-muted-foreground">{description}</p>}
                  {canManage && (
                    <div className="flex flex-wrap gap-2">
                      <Button variant="outline" className="pointer-coarse:h-11" onClick={() => { setNotice(""); setEditing(item); }}>{t("تعديل الخدمة")}</Button>
                      <Button variant="ghost" className="pointer-coarse:h-11" disabled={archive.isPending} onClick={() => archive.mutate(item)}>{item.is_active ? t("أرشفة الخدمة") : t("استعادة الخدمة")}</Button>
                    </div>
                  )}
                </article>
              );
            })}
            {items.length >= services.data.limit && <p>{tf("تظهر أحدث {n} خدمة فقط حاليًا.", { n: services.data.limit })}</p>}
            {archive.isError && <p role="alert">{t("لم يتم تأكيد تحديث الحالة. أعد تحميل القائمة قبل المحاولة مجددًا.")}</p>}
          </section>
          {canManage && (
            <ServiceForm key={editing?.id ?? "new"} service={editing ?? undefined} onReload={() => services.refetch()} onClose={editing ? () => setEditing(null) : undefined}
              onSaved={() => { setNotice(editing ? t("تم حفظ تعديل الخدمة.") : t("تمت إضافة الخدمة.")); setEditing(null); reload(); }} />
          )}
        </div>
      )}
      <section className={`${PANEL} space-y-4`}>
        <h2 className="text-lg font-bold">{t("طلبات الخدمة من الموقع")}</h2>
        <p className="text-sm text-muted-foreground">{t("اللي طلب خدمة من موقعك: كلّمه واتفق معاه على السعر.")}</p>
        {enquiries.isPending && <p role="status">{t("جارٍ تحميل طلبات الموقع...")}</p>}
        {enquiries.isError && <p role="alert">{t("تعذر تحميل طلبات الموقع. لم تتغير أي بيانات.")}</p>}
        {enquiries.data?.items.length === 0 && <p>{t("لسه مفيش طلبات من الموقع.")}</p>}
        {enquiries.data?.items.map((item) => {
          const service = enquiryServiceLabel(item, locale);
          return (
            <article key={item.id} className="space-y-2 rounded-xl border border-border p-4">
              <div className="flex flex-wrap justify-between gap-3">
                <h3 className="font-bold" dir="ltr">{item.reference}</h3>
                <span className="text-sm">{item.status === "new" ? t("جديد") : item.status === "contacted" ? t("تم التواصل") : t("مغلق")}</span>
              </div>
              <p className="font-semibold" dir="auto">{item.name} · <bdi dir="ltr">{item.phone}</bdi></p>
              {service && <p dir="auto">{tf("الخدمة: {name}", { name: service })}</p>}
              {item.note && <p className="whitespace-pre-wrap break-words" dir="auto">{item.note}</p>}
              {item.created_at && <time dateTime={item.created_at} dir="ltr" className="text-xs text-muted-foreground">{dateTime(item.created_at)}</time>}
              {item.work_reference && <p dir="auto" className="text-sm">{t("طلب العمل المرتبط:")} <bdi dir="ltr">{item.work_reference}</bdi></p>}
              {canManage && item.status !== "closed" && (
                <div className="flex flex-wrap gap-3 pt-1">
                  {item.status === "new" && <Button variant="outline" className="pointer-coarse:h-11" disabled={answer.isPending} onClick={() => { setNotice(""); answer.mutate({ id: item.id, status: "contacted" }); }}>{t("تم التواصل")}</Button>}
                  <Button variant="outline" className="pointer-coarse:h-11" disabled={answer.isPending} onClick={() => { setNotice(""); answer.mutate({ id: item.id, status: "closed" }); }}>{t("إغلاق الطلب")}</Button>
                </div>
              )}
            </article>
          );
        })}
        {answer.isError && <p role="alert">{t("تعذر تغيير حالة الطلب. قد يكون تغيّر من شخص آخر، حدّث الصفحة وحاول مرة أخرى. لم يتغير شيء آخر.")}</p>}
        {enquiries.data?.truncated && <p>{tf("تظهر أحدث {n} طلب فقط، توجد طلبات أخرى غير معروضة.", { n: enquiries.data.limit })}</p>}
      </section>
    </main>
  );
}
