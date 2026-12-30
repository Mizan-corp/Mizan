// The editor of a site made of sections (ADR-021 D18): the page's sections on one side, the page itself in the middle as
// visitors will get it, and the chosen section's words and look on the other.
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react';
import { createMediaClient, registerMediaClient } from '../../studio/mediaLibrary';
import { setUILang, syncUILang, uiDir, useUILang } from '../../studio/uiStrings';
import { LangSwitch } from '../Shell';
import { rememberSimpleLang, simpleDefaultLang, t, tf } from '../simpleStrings';
import { createEditorClient, type EditorClient, type EditorPage } from './api';
import { add, change, duplicate, firstWords, move, pick, remove, type Lang, type Registry, type Section, type SiteDocument } from './document';
import { FormContext, type Link } from './fields';
import HistoryBox from './HistoryBox';
import AddSection from './AddSection';
import PagesPanel from './PagesPanel';
import { PictureContext } from './Picture';
import Preview, { type Shown } from './Preview';
import { say, type Problem } from './problems';
import PublishBox from './PublishBox';
import SectionForm from './SectionForm';
import SiteForm, { SITE_PARTS } from './SiteForm';
import { useDraft, type Draft } from './useDraft';
import { usePreviewAddress } from './usePreviewAddress';
import './editor.css';

const WIDTHS = { start: { from: 220, to: 420, normal: 264 }, end: { from: 320, to: 640, normal: 420 } } as const;
type Side = keyof typeof WIDTHS;
const WHERE: Record<string, string> = {
  home: 'الرئيسية', shop: 'المتجر', cart: 'السلة', checkout: 'إتمام الطلب', 'service-list': 'الخدمات', booking: 'الحجز', track: 'المتابعة', account: 'حسابي',
  search: 'البحث', wishlist: 'المحفوظات', compare: 'المقارنة', 'article-list': 'المقالات',
  whatsapp: 'واتساب المحل', phone: 'رقم المحل', email: 'إيميل المحل', map: 'مكان المحل على الخريطة', anchor: 'قسم في الصفحة', record: 'منتج أو خدمة',
};

/** On a phone the three panes are one screen each, and these lead from one to the other. */
type Tab = 'page' | 'list' | 'form';
const TABS: [Tab, string][] = [['page', 'المعاينة'], ['list', 'الأقسام'], ['form', 'تعديل القسم']];
const NARROW = '(max-width:1023px)';
function useNarrow(): boolean {
  const [narrow, setNarrow] = useState(() => typeof matchMedia === 'function' && matchMedia(NARROW).matches);
  useEffect(() => {
    if (typeof matchMedia !== 'function') return;
    const query = matchMedia(NARROW), look = () => setNarrow(query.matches);
    look();
    query.addEventListener('change', look);
    return () => query.removeEventListener('change', look);
  }, []);
  return narrow;
}

/** What sits on every page: each is one document of the site, edited like a page and seen on the page that is open. */
const PARTS: [string, string][] = [['header', 'أعلى الموقع'], ['phone', 'شريط الموبايل'], ['footer', 'آخر الموقع'], ['overlays', 'فوق كل الصفحات']];

function storedWidth(side: Side): number {
  const kept = Number(localStorage.getItem(`mizan.editor.${side}`));
  const { from, to, normal } = WIDTHS[side];
  return kept >= from && kept <= to ? kept : normal;
}

/** The line between two panes: dragged, or moved with the arrow keys. */
function Divider({ side, width, label, onWidth }: { side: Side; width: number; label: string; onWidth: (width: number) => void }) {
  const { from, to } = WIDTHS[side];
  const fit = (n: number) => Math.round(Math.min(to, Math.max(from, n)));
  // Which way on the screen makes the pane wider: the start pane is on the right in Arabic.
  const grows = (el: HTMLElement) => ((getComputedStyle(el).direction === 'rtl') === (side === 'start') ? -1 : 1);
  const drag = (event: PointerEvent<HTMLDivElement>) => {
    const el = event.currentTarget, startX = event.clientX, way = grows(el);
    el.setPointerCapture(event.pointerId);
    const go = (e: globalThis.PointerEvent) => onWidth(fit(width + (e.clientX - startX) * way));
    const stop = () => { el.removeEventListener('pointermove', go); el.removeEventListener('pointerup', stop); el.removeEventListener('pointercancel', stop); };
    el.addEventListener('pointermove', go);
    el.addEventListener('pointerup', stop);
    el.addEventListener('pointercancel', stop);
  };
  const keys = (event: KeyboardEvent<HTMLDivElement>) => {
    const by = event.key === 'ArrowRight' ? 24 : event.key === 'ArrowLeft' ? -24 : 0;
    if (!by) return;
    event.preventDefault();
    onWidth(fit(width + by * grows(event.currentTarget)));
  };
  return <div className="se-divider" role="separator" tabIndex={0} aria-orientation="vertical" aria-label={label} aria-valuemin={from} aria-valuemax={to} aria-valuenow={width} onPointerDown={drag} onKeyDown={keys} />;
}

const SAVES: Record<Draft['save'], string> = { saved: 'محفوظ', saving: 'بنحفظ…', failed: 'ما اتحفظش', elsewhere: 'الصفحة اتغيّرت من مكان تاني' };

export default function SiteEditor({ apiBase, name, initialPageId, home, client: given }: {
  apiBase: string; name: string; initialPageId?: string | null; home: string; client?: EditorClient;
}) {
  const ui = useUILang();
  const client = useMemo(() => given ?? createEditorClient(apiBase), [given, apiBase]);
  const [registry, setRegistry] = useState<Registry | null>(null);
  const [all, setAll] = useState<EditorPage[]>([]);
  const [parts, setParts] = useState<EditorPage[]>([]);
  const [languages, setLanguages] = useState<Lang[]>(['ar', 'en']);
  const [failed, setFailed] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [looking, setLooking] = useState(false);
  const [managing, setManaging] = useState(false);
  const [awaited, setAwaited] = useState<Problem | null>(null); // a missing field on another page, opened once that page is
  const [pageId, setPageId] = useState<string | null>(null); // the page on screen
  const [partId, setPartId] = useState<string | null>(null); // the part of every page being edited, when it isn't the page itself
  const [siteId, setSiteId] = useState<string | null>(null); // the document of what belongs to the whole site
  const [goTo, setGoTo] = useState<{ document: string; section: string } | null>(null);
  const docId = partId ?? pageId;
  const pages = useMemo(() => all.filter((p) => p.status !== 'archived').sort((a, b) => Number(!!b.is_home) - Number(!!a.is_home)), [all]);
  const [selected, setSelected] = useState<string | null>(null);
  const [lang, setLang] = useState<Lang>('ar');
  const [shown, setShown] = useState<Shown>('both');
  const [asked, setTab] = useState<Tab>('page');
  const tab = asked === 'form' && !selected ? 'page' : asked; // nothing chosen, nothing to edit: a phone shows the page
  const narrow = useNarrow();
  const [widths, setWidths] = useState(() => ({ start: storedWidth('start'), end: storedWidth('end') }));
  const form = useRef<HTMLElement | null>(null);
  const draft = useDraft(client, docId);
  const address = usePreviewAddress(client);
  const pictures = useMemo(() => ({ at: address.base && pageId ? `${address.base}/${pageId}/section` : '', lang, version: draft.version }), [address.base, pageId, lang, draft.version]);

  const loadPages = async () => {
    const [every, shared] = await Promise.all([client.pages(), client.pages('group')]);
    setAll(every);
    setParts(shared.filter((p) => p.status !== 'archived'));
    return every.filter((p) => p.status !== 'archived');
  };
  const load = () => {
    setFailed(false);
    Promise.all([client.registry(), loadPages(), client.site()]).then(([types, open, site]) => {
      const list = ((site?.draft_tree ?? site?.published_tree) as { languages?: { list?: Lang[] } } | null)?.languages?.list;
      setRegistry(types);
      setSiteId(site?.id ?? null);
      if (list?.length) setLanguages(list);
      setLang(simpleDefaultLang()); // or the site's first language, when it hasn't this one
      setPageId((was) => was ?? (open.find((p) => p.id === initialPageId) ?? open.find((p) => p.is_home) ?? open[0])?.id ?? null);
    }, () => setFailed(true));
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(load, [client]);
  useEffect(() => { syncUILang(simpleDefaultLang()); }, []);
  useEffect(() => { registerMediaClient(createMediaClient({ baseUrl: apiBase })); }, [apiBase]);
  useEffect(() => { document.documentElement.lang = ui; document.documentElement.dir = uiDir(ui); }, [ui]);

  const { doc, sheet, undo, redo, edit } = draft;
  useEffect(() => { if (sheet) setLanguages(sheet.languages.list); }, [sheet]);
  useEffect(() => { if (!languages.includes(lang)) setLang(languages[0]!); }, [languages, lang]);
  useEffect(() => {
    const keys = (event: globalThis.KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'z') return;
      event.preventDefault();
      (event.shiftKey ? redo : undo)?.();
    };
    window.addEventListener('keydown', keys);
    return () => window.removeEventListener('keydown', keys);
  }, [undo, redo]);

  const types = useMemo(() => new Map(registry?.types.map((type) => [type.id, type])), [registry]);
  const section = doc?.sections.find((s) => s.id === selected);
  const type = section && types.get(section.type);
  useEffect(() => {
    if (!awaited || !(doc || sheet) || (awaited.document && awaited.document.id !== docId)) return;
    const { section: one } = say(awaited, doc, types, ui);
    setSelected(one);
    if (one) setTab('form');
    setAwaited(null);
  }, [awaited, doc, sheet, docId, types, ui]);
  useEffect(() => {
    if (!goTo || !doc || goTo.document !== docId) return;
    setSelected(goTo.section);
    setTab('form');
    setGoTo(null);
  }, [goTo, doc, docId]);
  const typeName = (s: Section) => pick(types.get(s.type)?.name, ui) || s.type;
  const says = (s: Section) => firstWords(s, types.get(s.type), ui);
  const pageTitle = (p: EditorPage) => pick(p.titles, ui) || p.slug;
  const partTitle = (template: string | null | undefined) => t(PARTS.find(([id]) => id === template)?.[1] ?? '');
  const nameOf = (id: string) => (id === siteId ? t('الموقع كله') : '') || (pages.filter((p) => p.id === id).map(pageTitle)[0] ?? parts.filter((p) => p.id === id).map((p) => partTitle(p.template))[0] ?? '');

  /** Opens a page, or a part of every page over the page that is on screen. */
  function openDocument(id: string) {
    setSelected(null);
    if (id === siteId) {
      setSelected('theme');
      if (!partId && doc && !doc.sections.length) setPageId(pages.find((p) => p.is_home)?.id ?? pageId); // colours show on a page with something in it
    }
    if (id === siteId || parts.some((p) => p.id === id)) return setPartId(id);
    setPartId(null);
    setPageId(id);
  }
  async function openPart(template: string) {
    const kept = parts.find((p) => p.template === template);
    if (kept) return openDocument(kept.id);
    const name = PARTS.find(([id]) => id === template)![1];
    const made = await client.create({ kind: 'group', template, titles: { ar: name, en: template }, tree: { schema: 2, kind: 'group', template, sections: [] } }).catch(() => null);
    if (!made) return;
    setParts((was) => [...was, made]);
    setSelected(null);
    setPartId(made.id);
  }

  function choose(id: string | null) {
    if (form.current) form.current.scrollTop = 0;
    if (!id || doc?.sections.some((s) => s.id === id)) { if (id) setTab('form'); return setSelected(id); }
    // Pressed in the preview, and it belongs to another document that is on the same page.
    const others = [pageId, ...parts.map((p) => p.id)].filter((other): other is string => !!other && other !== docId);
    void Promise.all(others.map((other) => client.page(other).catch(() => null))).then((found) => {
      const holder = found.find((d) => ((d?.draft_tree ?? d?.published_tree) as { sections?: Section[] } | null)?.sections?.some((s) => s.id === id));
      if (!holder) return;
      openDocument(holder.id);
      setGoTo({ document: holder.id, section: id });
    });
  }
  function resize(side: Side, width: number) {
    setWidths((was) => ({ ...was, [side]: width }));
    localStorage.setItem(`mizan.editor.${side}`, String(width));
  }
  const records = useMemo(() => client.records(ui), [client, ui]);
  const context = useMemo(() => ({
    ui, languages, icons: registry?.icons ?? {}, photo: (file: string) => file,
    pages: pages.map((p): [string, string] => [p.id, pageTitle(p)]),
    offers: registry?.records ?? [], records, writing: setLang,
    sections: (doc?.sections ?? []).filter((s) => s.id !== selected).map((s): [string, string] => [s.id, says(s) || typeName(s)]),
    where: ({ to }: Link) => {
      if (to.kind === 'page') return pages.filter((p) => p.id === to.page).map(pageTitle)[0] ?? t('صفحة اتشالت');
      if (to.kind === 'outside') return String(to.url);
      return t(WHERE[to.kind === 'template' ? String(to.template) : to.kind] ?? 'صفحة في الموقع');
    },
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [ui, languages, registry, pages, doc, selected, records]);

  if (failed || (registry && !pages.length && !managing)) {
    return (
      <Screen ui={ui}><div className="se-empty" role={failed ? 'alert' : undefined}>
        <h1>{failed ? t('المحرر ما فتحش') : t('موقعك لسه مفيهوش صفحات')}</h1>
        <div className="se-row">{failed ? <button type="button" className="mz-btn primary" onClick={load}>{t('حاول تاني')}</button>
          : <button type="button" className="mz-btn primary" onClick={() => setManaging(true)}>{t('اعمل صفحة')}</button>}
          <a className="mz-btn ghost" href={home}>{t('رجوع')}</a></div>
      </div></Screen>
    );
  }
  const speaks = <LangSwitch lang={ui} onPick={(l) => { rememberSimpleLang(l); setUILang(l); }} className="se-ui-lang" />;
  return (
    <PictureContext.Provider value={pictures}><Screen ui={ui}>
      <header className="se-top">
        <a className="mz-btn ghost" href={home}>{t('رجوع')}</a>
        <b className="se-name"><bdi>{name}</bdi></b>
        <span className={`se-save is-${draft.save}`} role="status">{t(SAVES[draft.save])}
          {draft.save === 'failed' && <button type="button" className="se-text-button" onClick={draft.retry}>{t('احفظ تاني')}</button>}
          {draft.save === 'elsewhere' && <button type="button" className="se-text-button" onClick={draft.reload}>{t('افتح آخر نسخة')}</button>}
        </span>
        <span className="se-tools">
          <button type="button" className="mz-btn ghost" disabled={!undo} onClick={undo}>{t('تراجع')}</button>
          <button type="button" className="mz-btn ghost" disabled={!redo} onClick={redo}>{t('رجّعها')}</button>
          <button type="button" className="mz-btn ghost" disabled={!docId || !pageId} onClick={() => setLooking(true)}>{t('النسخ القديمة')}</button>
        </span>
        {!narrow && speaks}
        <button type="button" className="mz-btn primary" onClick={() => setPublishing(true)}>{t('انشر')}</button>
      </header>
      {draft.refused.length > 0 && (
        <div className="se-refused" role="alert"><p>{t('آخر تعديل ما اتحفظش:')}</p>
          <ul>{draft.refused.slice(0, 3).map((problem) => { const { where, what } = say(problem, doc, types, ui); return <li key={problem.path}><bdi>{where}</bdi>: {what}</li>; })}</ul></div>
      )}
      <div className={`se-panes on-${tab}`} style={narrow ? undefined : { gridTemplateColumns: `${widths.start}px 8px minmax(0,1fr) 8px ${widths.end}px` }}>
        <nav className="se-pane" aria-label={t('الصفحة وأقسامها')}>
          <label className="se-field"><span className="se-label">{t('الصفحة')}</span>
            <select className="se-input" value={partId && partId !== siteId ? `part:${parts.find((p) => p.id === partId)?.template}` : docId ?? ''}
              onChange={(e) => (e.target.value.startsWith('part:') ? void openPart(e.target.value.slice(5)) : openDocument(e.target.value))}>
              <optgroup label={t('صفحات الموقع')}>{pages.map((p) => <option key={p.id} value={p.id}>{pageTitle(p)}</option>)}</optgroup>
              <optgroup label={t('في كل الصفحات')}>{PARTS.map(([id, says]) => <option key={id} value={`part:${id}`}>{t(says)}</option>)}</optgroup>
              {siteId && <optgroup label={t('الموقع كله')}><option value={siteId}>{t('الشكل والاسم والقوايم واللغات')}</option></optgroup>}
            </select></label>
          <button type="button" className="se-layout" onClick={() => setManaging(true)}><span>{t('الصفحات: جديدة، اسم، إخفاء')}</span></button>
          <h2>{partId ? nameOf(partId) : t('أقسام الصفحة')}</h2>
          {draft.loading === 'loading' && <p className="se-hint" role="status">{t('بنفتح الصفحة…')}</p>}
          {draft.loading === 'failed' && <p className="se-hint" role="alert">{t('الصفحة ما فتحتش.')} <button type="button" className="se-text-button" onClick={draft.reload}>{t('حاول تاني')}</button></p>}
          {draft.loading === 'older' && <p className="se-hint">{t('الصفحة دي لسه بالشكل القديم، ومش بتتعدّل من هنا.')}</p>}
          {sheet && (
            <ol className="se-layers">
              {SITE_PARTS.map(([id, says]) => (
                <li key={id} className={id === selected ? 'is-on' : undefined}><button type="button" className="se-layer" aria-current={id === selected || undefined} onClick={() => { setSelected(id); setTab('form'); }}><b>{t(says)}</b></button></li>
              ))}
            </ol>
          )}
          {doc && !doc.sections.length && <p className="se-hint">{t('الصفحة فاضية.')}</p>}
          {doc && (
            <ol className="se-layers">
              {doc.sections.map((s, n) => {
                const label = says(s) || typeName(s), on = s.id === selected;
                return (
                  <li key={s.id} className={on ? 'is-on' : undefined}>
                    <button type="button" className="se-layer" aria-current={on || undefined} onClick={() => choose(s.id)}>
                      <b>{typeName(s)}</b>{says(s) && <> <small><bdi>{says(s)}</bdi></small></>}
                      {s.show_on.length === 1 && <em>{s.show_on[0] === 'phone' ? t('الموبايل بس') : t('الكمبيوتر بس')}</em>}
                    </button>
                    {on && (
                      <div className="se-layer-tools">
                        <button type="button" disabled={n === 0} aria-label={tf('طلّع «{name}» لفوق', { name: label })} onClick={() => edit(move(doc, s.id, -1))}>↑</button>
                        <button type="button" disabled={n === doc.sections.length - 1} aria-label={tf('نزّل «{name}» لتحت', { name: label })} onClick={() => edit(move(doc, s.id, 1))}>↓</button>
                        <button type="button" onClick={() => { const [next, copy] = duplicate(doc, s.id); edit(next); setSelected(copy); }}>{t('كرّره')}</button>
                        <button type="button" className="is-remove" onClick={() => { edit(remove(doc, s.id)); setSelected(null); setTab('list'); }}>{t('احذفه')}</button>
                      </div>
                    )}
                  </li>
                );
              })}
            </ol>
          )}
          {doc && <button type="button" className="se-add" onClick={() => setAdding(true)}>{t('+ ضيف قسم')}</button>}
          {narrow && speaks}
        </nav>
        <Divider side="start" width={widths.start} label={t('عرض قايمة الأقسام')} onWidth={(w) => resize('start', w)} />
        <main className="se-middle" aria-label={t('المعاينة')}>
          <div className="se-view">
            {languages.length > 1 && <Pick label={t('لغة الموقع في المعاينة')} value={lang} onPick={setLang} options={languages.map((l) => [l, l === 'ar' ? t('الموقع بالعربي') : t('الموقع بالإنجليزي')])} />}
            {narrow ? <span className="se-hint">{t('دوس على أي قسم عشان تعدّله.')}</span>
              : <Pick label={t('الشاشة')} value={shown} onPick={setShown} options={[['both', t('الاتنين')], ['computer', t('كمبيوتر')], ['phone', t('موبايل')]]} />}
          </div>
          {pageId && (partId || draft.loading !== 'older') && <Preview address={address} pageId={pageId} lang={lang} shown={narrow ? 'phone' : shown} selected={selected} version={draft.version} onPick={choose} />}
        </main>
        <Divider side="end" width={widths.end} label={t('عرض خانات القسم')} onWidth={(w) => resize('end', w)} />
        <aside className="se-pane" ref={form} aria-label={t('القسم اللي اخترته')}>
          {sheet && registry ? (
            <FormContext.Provider value={context}>
              <h2>{t(SITE_PARTS.find(([id]) => id === selected)?.[1] ?? 'شكل الموقع')}</h2>
              <SiteForm sheet={sheet} part={selected ?? 'theme'} offer={registry.site} ui={ui} onChange={edit} />
            </FormContext.Provider>
          ) : doc && section && type ? (
            <FormContext.Provider value={context}>
              <h2>{pick(type.name, ui)}</h2>
              <SectionForm key={section.id} section={section} type={type} ui={ui} motion={registry?.motion ?? {}} languages={languages} onChange={(next, field) => edit(change(doc, section.id, () => next), field)} />
            </FormContext.Provider>
          ) : <p className="se-hint">{section ? t('القسم ده من وحدة مقفولة، فمش بيتعدّل دلوقتي.') : t('اختار قسم من القايمة أو دوس عليه في المعاينة.')}</p>}
        </aside>
      </div>
      {narrow && (
        <div className="se-tabs" role="group" aria-label={t('إيه اللي على الشاشة')}>
          {TABS.map(([id, label]) => <button key={id} type="button" aria-pressed={tab === id} disabled={id === 'form' && !selected} onClick={() => setTab(id)}>{t(label)}</button>)}
        </div>
      )}
      {publishing && <PublishBox client={client} ui={ui} address={siteAddress(address.base)} settle={draft.settle} onClose={() => setPublishing(false)}
        page={nameOf} homeId={pages.find((p) => p.is_home)?.id ?? null}
        onHide={async (id) => { await client.hide(id, true); await loadPages(); }}
        say={(problem) => say(problem, !problem.document || problem.document.id === docId ? doc : null, types, ui)}
        onGoogle={() => { setPublishing(false); if (siteId) { openDocument(siteId); setSelected('search_engines'); setTab('form'); } }}
        onOpen={(problem) => {
          setPublishing(false);
          setAwaited(problem);
          if (problem.document && nameOf(problem.document.id)) openDocument(problem.document.id);
        }} />}
      {looking && docId && pageId && <HistoryBox client={client} documentId={docId} pageId={pageId} name={nameOf(docId)} page={nameOf} address={address} lang={lang} shown={shown} ui={ui}
        settle={draft.settle} onClose={() => setLooking(false)}
        onBack={(tree) => { edit(tree as SiteDocument); setSelected(sheet ? 'theme' : null); setLooking(false); }}
        onDiscarded={() => { setLooking(false); draft.reload(); void loadPages(); }} />}
      {adding && doc && <AddSection doc={doc} types={registry?.types ?? []} ui={ui} after={section ? says(section) || typeName(section) : ''} onClose={() => setAdding(false)}
        onAdd={(what, preset) => {
          const [next, id] = add(doc, what, preset, selected, languages);
          edit(next);
          setSelected(id);
          setTab('form');
          setAdding(false);
        }} />}
      {managing && <PagesPanel client={client} pages={all} current={pageId} ui={ui} languages={languages} onClose={() => setManaging(false)}
        onChanged={async () => { const open = await loadPages(); setPageId((was) => (open.some((p) => p.id === was) ? was : (open.find((p) => p.is_home) ?? open[0])?.id ?? null)); }}
        onOpen={(id) => { setManaging(false); setSelected(null); setPartId(null); setPageId(id); }} />}
    </Screen></PictureContext.Provider>
  );
}

/** Where visitors open the site: the preview's address without the preview (POST /site/preview). */
function siteAddress(base: string): string {
  const at = base.indexOf('/_preview/');
  return at < 0 ? '' : `${base.slice(0, at)}/`;
}

function Screen({ ui, children }: { ui: Lang; children: ReactNode }) {
  return <div className="mz-home se-app" dir={uiDir(ui)} lang={ui}>{children}</div>;
}

function Pick<T extends string>({ label, value, options, onPick }: { label: string; value: T; options: [T, string][]; onPick: (value: T) => void }) {
  return (
    <span className="sm-seg" role="group" aria-label={label}>
      {options.map(([id, says]) => <button key={id} type="button" aria-pressed={value === id} className={value === id ? 'on' : ''} onClick={() => onPick(id)}>{says}</button>)}
    </span>
  );
}
