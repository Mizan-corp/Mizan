// One guide (/guides/{id}, and /guides/new): what the shop writes, and putting it on the website.
import { useEffect, useState } from "react";
import { ArrowRight, Check, ExternalLink, Eye } from "lucide-react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import {
  AlertDialog, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/kit/alert-dialog";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { Textarea } from "@/components/kit/textarea";
import { ErrorBox } from "@/components/ui";
import { ApiError, isUnreachable } from "@/lib/api";
import { formatTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import Choices from "@app/components/Choices";
import { useLeaving } from "@app/framework/settings/leaving";
import { useBeside } from "@app/framework/settings/Preview";
import { useErpText } from "@app/lib/erpStrings";
import { TenantLink, useTenantNav } from "@app/lib/tenant";
import MenuOffer from "@app/platform/site/components/MenuOffer";
import { GUIDE_WORDS } from "../guidesStrings";
import { type Changed, type Guide, type PreviewIn, type Site, changedSince, useDeleteGuide, useGuide, useSaveGuide, useSite } from "../api";
import BodyEditor from "../components/BodyEditor";
import GuideState from "../components/GuideState";
import LeadsTo from "../components/LeadsTo";
import { Field, Panel, Wrong } from "../components/Panel";
import PhotoField from "../components/PhotoField";
import RecordPicker from "../components/RecordPicker";
import SitePreview, { PreviewDialog } from "../components/SitePreview";
import { EMPTY, type Form, type Need, type Side, bare, bodyOf, dirOf, formOf, listed, missing, same, titleOf, when } from "../lib";

type Done = "published" | "saved" | "draft" | "off";
const DONE: Record<Done, string> = {
  published: "اتنشر على الموقع", saved: "اتحفظ، والموقع اتحدّث", draft: "المسودة اتحفظت", off: "اتشال من الموقع وبقى مسودة",
};
const NEEDS: Record<Need, [string, string]> = { title: ["العنوان", "a title"], body: ["الكلام", "the text"], record: ["الخدمة أو المنتج", "a service or product"] };
const EXAMPLE: Record<Side, string> = { ar: "اللابتوب بيسخن ليه؟", en: "Why does my laptop overheat?" };

export default function GuidePage() {
  const { t } = useErpText(GUIDE_WORDS);
  const { guideId = "" } = useParams();
  const id = guideId === "new" ? null : guideId;
  const guide = useGuide(id), site = useSite();
  // Only when there is nothing to show yet: a later refresh that fails never takes the form, and what is typed in it, away.
  const failed = (id && !guide.data && guide.error) || (!site.data && site.error);
  // Opened again after someone else's save: the form starts from what is there now.
  const [round, setRound] = useState(0);

  if (failed) {
    const gone = failed instanceof ApiError && (failed.status === 404 || failed.status === 422);
    return (
      <div className="flex max-w-[680px] flex-col gap-4">
        <Back />
        {gone ? (
          <section className="rounded-xl border border-border bg-card px-6 py-11 text-center">
            <h1 className="text-lg font-semibold">{t("الدليل ده مش موجود")}</h1>
            <p className="text-sm text-muted-foreground">{t("ممكن يكون اتمسح.")}</p>
          </section>
        ) : <ErrorBox message={t("معرفناش نفتح الدليل")} onRetry={() => { void guide.refetch(); void site.refetch(); }} />}
      </div>
    );
  }
  if (!site.data || (id && !guide.data)) return <Loading />;
  return <Editor key={round} guide={guide.data ?? null} site={site.data} reopen={async () => {
    const { isSuccess } = await guide.refetch();
    if (isSuccess) setRound((n) => n + 1);
    return isSuccess;
  }} />;
}

function Editor({ guide, site, reopen }: { guide: Guide | null; site: Site; reopen: () => Promise<boolean> }) {
  const { t, tf, en, named, lang } = useErpText(GUIDE_WORDS);
  const { tenantTo } = useTenantNav();
  const navigate = useNavigate(), location = useLocation();
  const save = useSaveGuide(), remove = useDeleteGuide();

  const [main, other] = site.languages;
  const [saved, setSaved] = useState(guide);
  const [form, setForm] = useState<Form>(() => (guide ? formOf(guide) : EMPTY));
  const [side, setSide] = useState<Side>(en && site.languages.includes("en") && guide?.title_en ? "en" : main);
  const [marked, setMarked] = useState(false);
  const [done, setDone] = useState<Done | null>((location.state as { done?: Done } | null)?.done ?? null);
  const [refused, setRefused] = useState<{ what: string; why: string } | null>(null);
  const [theirs, setTheirs] = useState<(Changed & { published: boolean; typed: boolean }) | null>(null);
  const [open, setOpen] = useState<"record" | "delete" | "preview" | null>(null);
  const [sending, setSending] = useState(false);
  const [to, setTo] = useState<{ path: string; done?: Done } | null>(null);

  const published = !!saved?.published;
  const before = saved ? formOf(saved) : EMPTY;
  const dirty = !same(form, before);
  const left = missing(form, main, site.sources.length > 0);
  const wrong = (need: Need) => marked && left.includes(need);
  const names = (needs: Need[]) => listed(needs.map((n) => NEEDS[n][en ? 1 : 0]), en);
  const leaving = useLeaving(dirty || sending);
  const busy = save.isPending || remove.isPending || sending;

  // Once nothing is unsaved, so the question above doesn't stand in the way.
  useEffect(() => {
    if (to && !dirty) navigate(tenantTo(to.path), { replace: !!to.done, state: to.done ? { done: to.done } : null });
  }, [to, dirty, navigate, tenantTo]);

  const change = (more: Partial<Form>) => { setForm((f) => ({ ...f, ...more })); setDone(null); setRefused(null); };
  const discard = () => { setForm(before); setMarked(false); setRefused(null); };

  const send = async (onSite: boolean, version = saved?.version, going = false) => {
    const sent = form;
    setDone(null); setRefused(null); setTheirs(null);
    try {
      const now = await save.mutateAsync({ id: saved?.id ?? null, data: { ...sent, record: sent.record && { source: sent.record.source, id: sent.record.id }, published: onSite, version } });
      const what: Done = onSite ? (published ? "saved" : "published") : published ? "off" : "draft";
      // What was typed while it was being saved stays, unsaved.
      setForm((f) => (same(f, sent) ? formOf(now) : f));
      setSaved(now);
      setMarked(false);
      setDone(what);
      if (!saved && !going) setTo({ path: `/guides/${now.id}`, done: what });
    } catch (err) {
      leaving.stay();
      const changed = changedSince(err);
      if (changed) setTheirs({ ...changed, published: onSite, typed: dirty });
      else setRefused({ what: "متحفظش", why: isUnreachable(err) ? "اللي كتبته لسه هنا. اتأكد من النت وجرّب تاني." : (err as Error).message });
    }
  };
  /** Put it on the website, or save what is there: with something missing, go to the first instead. */
  const publish = () => {
    if (!left.length) { void send(true); return; }
    setMarked(true);
    setDone(null);
    if (left[0] !== "record") setSide(main);
    setTimeout(() => {
      const first = document.getElementById(`g-${left[0]}`);
      first?.scrollIntoView?.({ block: "center" });
      first?.focus({ preventScroll: true });
    });
  };
  const erase = async () => {
    if (!saved) return;
    try {
      await remove.mutateAsync({ id: saved.id, version: saved.version });
      setForm(before);
      setTo({ path: "/guides" });
    } catch (err) {
      const changed = changedSince(err);
      if (changed) setTheirs({ ...changed, published, typed: false });
      else setRefused({ what: "ماتمسحش", why: isUnreachable(err) ? "اتأكد من النت وجرّب تاني." : (err as Error).message });
    } finally {
      setOpen(null);
    }
  };

  const openTheirs = async () => {
    if (await reopen()) return;
    setTheirs(null);
    setRefused({ what: "معرفناش نفتح النسخة الجديدة", why: "اللي كتبته لسه هنا. اتأكد من النت وجرّب تاني." });
  };

  const write = (text: string) => change(side === "en" ? { title_en: text } : { title: text });
  const otherText = other && (titleOf(form, other).trim() ? 1 : 0) + (bare(bodyOf(form, other)) ? 1 : 0);
  const called = named(before.title, before.title_en) || before.title_en || t("من غير عنوان");
  const head = saved ? t("تعديل الدليل") : t("دليل جديد");
  const bar = done || refused || !published || dirty;
  const beside = useBeside();
  const seen: PreviewIn = {
    id: saved?.id ?? null, language: side, title: form.title, title_en: form.title_en, body: form.body, body_en: form.body_en, photo_url: form.photo_url,
    record: form.record && { source: form.record.source, id: form.record.id }, published_at: saved?.published_at ?? null,
  };

  const [beforeName, afterName] = !theirs ? [] : tf(theirs.changed_by ? "فيه نسخة تانية اتحفظت {when} باسم {name}." : "فيه نسخة تانية اتحفظت {when}.",
    { when: `${when(theirs.changed_at)} ${formatTime(theirs.changed_at).replace(" ", "\u00a0")}` }).split("{name}");

  return (
    <div className="xl:grid xl:grid-cols-[minmax(0,680px)_320px] xl:items-start xl:gap-x-8">
      <header className="mb-4 max-w-[680px] xl:col-span-2">
        <Back />
        <div className="flex items-center justify-between gap-3">
          <h1 className="text-2xl font-semibold tracking-tight">{head}</h1>
          {!beside && <Button variant="ghost" size="icon" className="-me-2 size-11" aria-label={t("شوف شكله على الموقع")} onClick={() => setOpen("preview")}><Eye className="size-5" aria-hidden /></Button>}
        </div>
        <div className="flex min-h-8 flex-wrap items-center gap-x-4.5">
          <GuideState published={published} />
          {saved?.address && <SiteLink href={saved.address}>{t("افتحه على الموقع")}</SiteLink>}
        </div>
      </header>

      <div className="flex max-w-[680px] min-w-0 flex-col gap-4">
        <Panel>
          {other && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-3 sm:px-5">
              <Choices label={t("لغة الكلام")} picked={side} onPick={(next) => { if (next) setSide(next); }}
                       options={site.languages.map((l) => ({ id: l, name: l === "ar" ? "العربي" : "English", lang: l }))} />
              <p className="text-[13px] leading-relaxed text-muted-foreground empty:hidden">
                {otherText === 2 ? "" : otherText ? t(other === "en" ? "كمّل العنوان والكلام عشان يظهر في موقعك الإنجليزي." : "كمّل العنوان والكلام عشان يظهر في موقعك العربي.")
                  : t(other === "en" ? "الإنجليزي اختياري. من غيره الدليل مش هيظهر في موقعك الإنجليزي." : "العربي اختياري. من غيره الدليل مش هيظهر في موقعك العربي.")}
              </p>
            </div>
          )}
          <Field className={cn(other && "first:border-t")}>
            <label htmlFor="g-title" className="mb-1.5 block text-sm font-medium">{t("العنوان")}</label>
            <Textarea id="g-title" rows={1} maxLength={120} dir={side === "ar" ? "rtl" : "ltr"} lang={side} placeholder={EXAMPLE[side]} value={titleOf(form, side)}
                      className="min-h-12 resize-none bg-card px-3.5 py-2.5 text-[17px] leading-relaxed font-medium md:text-[17px]"
                      aria-invalid={wrong("title") && side === main} aria-describedby={wrong("title") && side === main ? "g-title-wrong" : undefined}
                      onChange={(e) => write(e.target.value.replace(/\n/g, " "))} onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) e.preventDefault(); }} />
            {wrong("title") && side === main && <Wrong id="g-title-wrong">{t("اكتب العنوان.")}</Wrong>}
          </Field>
          <PhotoField url={form.photo_url} onChange={(photo_url) => change({ photo_url })} onBusy={setSending} />
          <Field>
            <span id="g-body-name" className="mb-1.5 block text-sm font-medium">{t("الكلام")}</span>
            <BodyEditor key={side} id="g-body" side={side} value={bodyOf(form, side)} onChange={(html) => change(side === "en" ? { body_en: html } : { body: html })}
                        labelledBy="g-body-name" describedBy={wrong("body") && side === main ? "g-body-wrong" : undefined} invalid={wrong("body") && side === main} />
            {wrong("body") && side === main && <Wrong id="g-body-wrong">{t("اكتب الدليل.")}</Wrong>}
          </Field>
        </Panel>

        {(site.sources.length > 0 || form.record) && <LeadsTo record={form.record} site={site} wrong={wrong("record")} onChoose={() => setOpen("record")} />}

        {saved && (
          <Panel>
            <div className="flex items-center justify-between gap-4 px-4 py-4 sm:px-5">
              <div>
                <h2 className="text-sm font-medium">{published ? t("شيله من الموقع") : t("امسح الدليل")}</h2>
                <p className="text-[13px] text-muted-foreground">{published ? t("بيرجع مسودة عندك، وترجّعه وقت ما تحب.") : t("بيتمسح خالص ومش بيرجع.")}</p>
              </div>
              {published ? <Button variant="outline" className="h-9 px-3" disabled={busy} onClick={() => void send(false)}>{t("شيله")}</Button>
                : <Button variant="outline" className="h-9 px-3 text-destructive-ink" disabled={busy} onClick={() => setOpen("delete")}>{t("امسحه")}</Button>}
            </div>
          </Panel>
        )}

        {done === "published" && <MenuOffer address="guides" name={t("الأدلة")} />}
        {bar && (
          <div className="sticky bottom-0 z-20 -mx-4 flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-border bg-card px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] shadow-[0_-6px_20px_rgb(38_35_33/0.06)] md:mx-0 md:rounded-t-xl md:border-x">
            <div role={refused ? "alert" : "status"} className={cn("me-auto min-w-0 text-sm font-medium max-sm:w-full", refused && "text-destructive-ink")}>
              {refused ? <>{t(refused.what)}<Small>{t(refused.why)}</Small></>
                : done ? (
                  <span className="flex flex-wrap items-center gap-x-2.5">
                    <Check className="size-4.5 text-success-ink" aria-hidden />{t(DONE[done])}
                    {done === "published" && saved?.address && <SiteLink href={saved.address}>{t("افتحه")}</SiteLink>}
                  </span>
                ) : published ? <>{t("فيه تعديل متحفظش")}<Small>{left.length ? tf("ناقص: {what}.", { what: names(left) }) : t("لما تحفظه بيظهر على الموقع على طول.")}</Small></>
                : left.length ? tf("ناقص عشان يتنشر: {what}", { what: names(left) }) : t("جاهز للنشر")}
            </div>
            {published ? dirty && !done && (
              <>
                <Button variant="outline" className="h-11 max-sm:flex-1 md:h-10" disabled={busy} onClick={discard}>{t("سيبه زي ما كان")}</Button>
                <Button className="h-11 min-w-28 max-sm:flex-1 md:h-10" disabled={busy} onClick={publish}>{save.isPending ? t("بنحفظ…") : refused ? t("جرّب تاني") : t("احفظ")}</Button>
              </>
            ) : (
              <>
                <Button variant="outline" className="h-11 max-sm:flex-1 md:h-10" disabled={busy || !dirty} onClick={() => void send(false)}>{t("احفظ المسودة")}</Button>
                <Button className="h-11 min-w-28 max-sm:flex-1 md:h-10" disabled={busy} onClick={publish}>{save.isPending ? t("بنحفظ…") : t("انشر")}</Button>
              </>
            )}
          </div>
        )}
      </div>

      {beside && (
        <aside className="sticky top-22">
          <h2 className="mb-2 text-[13px] font-medium text-muted-foreground">{t("كده هيبان للزبون")}</h2>
          <SitePreview data={seen} className="h-[min(46rem,calc(100dvh-15.5rem))]" />
        </aside>
      )}

      {open === "preview" && <PreviewDialog data={seen} onClose={() => setOpen(null)} />}
      {open === "record" && <RecordPicker sources={site.sources} current={form.record} onPick={(record) => { change({ record }); setOpen(null); }} onClose={() => setOpen(null)} />}

      <AlertDialog open={open === "delete"} onOpenChange={(is) => { if (!is) setOpen(null); }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("تمسح الدليل ده؟")}</AlertDialogTitle>
            <AlertDialogDescription><bdi dir={dirOf(called)}>{called}</bdi></AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <Button variant="outline" onClick={() => setOpen(null)}>{t("سيبه")}</Button>
            <Button variant="destructive" disabled={remove.isPending} onClick={() => void erase()}>{t("امسحه خالص")}</Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* Closed without an answer, what was typed stays, and the next save asks again. */}
      <AlertDialog open={!!theirs} onOpenChange={(is) => { if (!is) setTheirs(null); }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("حد حفظ الدليل ده بعد ما فتحته")}</AlertDialogTitle>
            <AlertDialogDescription>
              {beforeName}{theirs?.changed_by && <bdi lang={lang(theirs.changed_by)}>{theirs.changed_by}</bdi>}{afterName}
              {theirs?.typed && ` ${t("اللي كتبته لسه هنا ومتحفظش، ولو فتحت النسخة الجديدة هيروح.")}`}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <Button variant={theirs?.typed ? "outline" : "default"} onClick={() => void openTheirs()}>{t("افتح النسخة الجديدة")}</Button>
            {theirs?.typed && <Button disabled={busy} onClick={() => void send(theirs.published, theirs.version)}>{t("احفظ بتاعتي")}</Button>}
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AlertDialog open={leaving.waiting} onOpenChange={(is) => { if (!is) leaving.stay(); }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("تخرج من غير ما تحفظ؟")}</AlertDialogTitle>
            <AlertDialogDescription>{t("التغييرات اللي عملتها في الصفحة دي هتضيع.")}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <Button variant="ghost" onClick={leaving.stay}>{t("كمّل تعديل")}</Button>
            <Button variant="outline" onClick={() => { leaving.leave(); setSending(false); discard(); }}>{t("اخرج من غير حفظ")}</Button>
            {!sending && (!published || !left.length) && <Button disabled={busy} onClick={() => { leaving.leave(); void send(published, saved?.version, true); }}>{t("احفظ واخرج")}</Button>}
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

function Back() {
  const { t } = useErpText(GUIDE_WORDS);
  return (
    <TenantLink to="/guides" className="inline-flex min-h-8 items-center gap-1 text-[13px] text-primary hover:underline pointer-coarse:min-h-11">
      <ArrowRight className="size-3.5 ltr:rotate-180" aria-hidden />{t("الأدلة")}
    </TenantLink>
  );
}

const Small = ({ children }: { children: string }) => <small className="block text-[13px] leading-relaxed font-normal text-muted-foreground">{children}</small>;

const SiteLink = ({ href, children }: { href: string; children: string }) => (
  <a href={href} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 text-[13px] text-primary underline underline-offset-4 pointer-coarse:min-h-11">
    <ExternalLink className="size-3.5" aria-hidden />{children}
  </a>
);

function Loading() {
  const { t } = useErpText(GUIDE_WORDS);
  return (
    <div role="status" aria-label={t("جاري التحميل")} className="flex max-w-[680px] flex-col gap-4">
      <Skeleton className="h-8 w-44" />
      <Skeleton className="h-96 w-full rounded-xl" />
      <Skeleton className="h-28 w-full rounded-xl" />
    </div>
  );
}
