// The site's pages: a new one, their names and addresses, which one is the home page, and which ones visitors can open.
import { useEffect, useRef, useState } from 'react';
import { SiteApiError, slugFromName } from '../../studio/sitePages';
import { t, tf } from '../simpleStrings';
import type { EditorClient, EditorPage } from './api';
import { copyOf, isSectionsPage, pick, type Lang, type SiteDocument, type Words } from './document';

const ADDRESS = /^[a-z0-9]+(?:-[a-z0-9]+)*$/, OWN = ['ar', 'en', 'api', 'site', 'healthz'];
const LANGUAGES: Record<Lang, string> = { ar: 'بالعربي', en: 'بالإنجليزي' };

const stateOf = (page: EditorPage): string =>
  page.is_home ? 'الرئيسية' : page.hidden ? 'مخفية عن الزوار' : page.published ? 'ظاهرة للزوار' : 'لسه ما اتنشرتش';

export default function PagesPanel({ client, pages, current, ui, languages, onChanged, onOpen, onClose }: {
  client: EditorClient; pages: EditorPage[]; current: string | null; ui: Lang; languages: Lang[];
  onChanged: () => Promise<void>; onOpen: (id: string) => void; onClose: () => void;
}) {
  const box = useRef<HTMLDialogElement | null>(null);
  useEffect(() => { box.current?.showModal?.(); }, []);
  const open = pages.filter((p) => p.status !== 'archived').sort((a, b) => Number(!!b.is_home) - Number(!!a.is_home));
  const [chosen, setChosen] = useState<string | null>(current);
  const [making, setMaking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ bad?: string; removed?: EditorPage } | null>(null);
  const title = (p: EditorPage) => pick(p.titles, ui) || p.slug;

  async function run(what: () => Promise<unknown>, after?: () => void) {
    setBusy(true);
    setSaid(null);
    try {
      await what();
      await onChanged();
      after?.();
    } catch (error) {
      setSaid({ bad: (ui === 'ar' && error instanceof SiteApiError && error.detail) || t('ما اتعملش. حاول تاني.') });
    } finally {
      setBusy(false);
    }
  }
  const free = (wanted: string) => {
    for (let n = 1; ; n += 1) {
      const slug = n === 1 ? wanted : `${wanted}-${n}`;
      if (!OWN.includes(slug) && !pages.some((p) => p.slug === slug)) return slug;
    }
  };
  const wrong = (slug: string, but?: string) => !ADDRESS.test(slug) || slug.length > 80 ? t('حروف إنجليزي صغيرة وأرقام وشرطة بس.')
    : OWN.includes(slug) || pages.some((p) => p.slug === slug && p.id !== but) ? t('العنوان ده مستخدم.') : '';

  /** A page with these names at this address: empty, or as another one is now. */
  async function make(titles: Words, slug: string, from: string | null) {
    let tree: SiteDocument = { schema: 2, kind: 'page', template: null, sections: [] };
    if (from) {
      const page = await client.page(from), was = page.draft_tree ?? page.published_tree;
      if (!isSectionsPage(was)) throw new Error('not made of sections');
      tree = copyOf(was);
    }
    return client.create({ slug, titles, tree });
  }
  function duplicate(page: EditorPage) {
    const titles: Words = Object.fromEntries(Object.entries(page.titles).map(([lang, name]) => [lang, `${name} ${lang === 'ar' ? '(نسخة)' : '(copy)'}`.slice(-120)]));
    let made = '';
    void run(async () => { made = (await make(titles, free(page.slug), page.id)).id; }, () => setChosen(made));
  }

  return (
    <dialog className="se-dialog is-wide" ref={box} aria-labelledby="se-pages" aria-busy={busy} onClose={onClose}>
      <div className="se-dialog-head">
        <h2 id="se-pages">{t('صفحات الموقع')}</h2>
        <button type="button" className="mz-btn ghost" onClick={onClose}>{t('اقفل')}</button>
      </div>
      {said?.bad && <p className="se-wrong" role="alert">{said.bad}</p>}
      {said?.removed && <p role="status">{tf('«{name}» اتشالت من الموقع.', { name: title(said.removed) })}{' '}
        <button type="button" className="se-text-button" onClick={() => { const { id } = said.removed!; void run(() => client.bringBack(id), () => setChosen(id)); }}>{t('رجّع الصفحة تاني')}</button></p>}
      {making ? (
        <NewPage pages={open} title={title} languages={languages} busy={busy} free={free} wrong={wrong} onBack={() => setMaking(false)}
          onMake={(titles, slug, from) => { let made = ''; void run(async () => { made = (await make(titles, slug, from)).id; }, () => onOpen(made)); }} />
      ) : (
        <>
          <ul className="se-pages">
            {open.map((page) => {
              const on = page.id === chosen;
              return (
                <li key={page.id} className={on ? 'is-on' : undefined}>
                  <button type="button" className="se-page" aria-expanded={on} onClick={() => setChosen(on ? null : page.id)}>
                    <b><bdi>{title(page)}</bdi></b> <small dir="ltr">{page.is_home ? '/' : `/${page.slug}`}</small> <em>{t(stateOf(page))}</em>
                  </button>
                  {on && (
                    <div className="se-page-form">
                      <Names key={JSON.stringify(page.titles)} titles={page.titles} languages={languages} busy={busy} onSave={(titles) => void run(() => client.rename(page.id, titles))} />
                      {page.published || page.is_home ? null
                        : <Address key={page.slug} slug={page.slug} busy={busy} wrong={(slug) => wrong(slug, page.id)} onSave={(slug) => void run(() => client.address(page.id, slug))} />}
                      <div className="se-row">
                        <button type="button" className="mz-btn primary" onClick={() => onOpen(page.id)}>{t('عدّل الصفحة')}</button>
                        {!page.is_home && (
                          <>
                            <button type="button" className="mz-btn ghost" disabled={busy} onClick={() => void run(() => client.hide(page.id, !page.hidden))}>{page.hidden ? t('أظهرها للزوار') : t('اخفيها عن الزوار')}</button>
                            <button type="button" className="mz-btn ghost" disabled={busy || !page.published || page.hidden || page.place !== 'page'} onClick={() => void run(() => client.makeHome(page.id))}>{t('خليها الرئيسية')}</button>
                          </>
                        )}
                        <button type="button" className="mz-btn ghost" disabled={busy} onClick={() => duplicate(page)}>{t('كرّرها')}</button>
                        {!page.is_home && page.place === 'page' && (
                          <button type="button" className="mz-btn ghost is-remove" disabled={busy} onClick={() => void run(() => client.remove(page.id), () => { setChosen(null); setSaid({ removed: page }); })}>{t('احذفها')}</button>
                        )}
                      </div>
                      {page.is_home ? <small>{t('الصفحة الرئيسية بتفضل ظاهرة. عشان تغيّرها، خلي صفحة تانية هي الرئيسية.')}</small>
                        : page.place !== 'page' ? <small>{t('صفحة أساسية في الموقع: ممكن تخفيها، ومش بتتحذف.')}</small>
                          : !page.published ? <small>{t('هتظهر للزوار لما تنشر. بعد كده تقدر تخليها الرئيسية، وعنوانها بيثبت.')}</small> : null}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          <button type="button" className="se-add" onClick={() => { setSaid(null); setMaking(true); }}>{t('+ صفحة جديدة')}</button>
        </>
      )}
    </dialog>
  );
}

function NameInputs({ titles, languages, onChange }: { titles: Words; languages: Lang[]; onChange: (titles: Words) => void }) {
  return (
    <div className={languages.length > 1 ? 'se-pair' : undefined}>
      {languages.map((lang) => (
        <label key={lang} className="se-lang"><small>{t(LANGUAGES[lang])}</small>
          <input className="se-input" dir={lang === 'ar' ? 'rtl' : 'ltr'} lang={lang} maxLength={120} value={titles[lang] ?? ''} onChange={(e) => onChange({ ...titles, [lang]: e.target.value })} /></label>
      ))}
    </div>
  );
}
const written = (titles: Words): Words => Object.fromEntries(Object.entries(titles).map(([lang, name]) => [lang, name.trim()]).filter(([, name]) => name));

function Names({ titles, languages, busy, onSave }: { titles: Words; languages: Lang[]; busy: boolean; onSave: (titles: Words) => void }) {
  const [now, setNow] = useState(titles);
  const next = written(now), changed = JSON.stringify(next) !== JSON.stringify(written(titles));
  return (
    <div className="se-field" role="group" aria-label={t('اسم الصفحة')}><span className="se-label">{t('اسم الصفحة')}</span>
      <NameInputs titles={now} languages={languages} onChange={setNow} />
      {changed && <div className="se-row"><button type="button" className="mz-btn ghost" disabled={busy || !Object.keys(next).length} onClick={() => onSave(next)}>{t('احفظ الاسم')}</button><small>{t('بيظهر للناس لما تنشر.')}</small></div>}
    </div>
  );
}

function AddressInput({ value, bad, onChange }: { value: string; bad: string; onChange: (slug: string) => void }) {
  return (
    <label className="se-field"><span className="se-label">{t('عنوان الصفحة')}</span>
      <input className="se-input" dir="ltr" spellCheck={false} value={value} aria-invalid={!!bad} onChange={(e) => onChange(e.target.value.trim().toLowerCase())} />
      {bad ? <small className="se-wrong" role="alert">{bad}</small> : <small>{t('اللي بيتكتب بعد اسم موقعك.')} <bdi dir="ltr">/{value}</bdi></small>}
    </label>
  );
}

function Address({ slug, busy, wrong, onSave }: { slug: string; busy: boolean; wrong: (slug: string) => string; onSave: (slug: string) => void }) {
  const [now, setNow] = useState(slug), bad = now === slug ? '' : wrong(now);
  return (
    <>
      <AddressInput value={now} bad={bad} onChange={setNow} />
      {now !== slug && <div className="se-row"><button type="button" className="mz-btn ghost" disabled={busy || !!bad} onClick={() => onSave(now)}>{t('احفظ العنوان')}</button></div>}
    </>
  );
}

function NewPage({ pages, title, languages, busy, free, wrong, onMake, onBack }: {
  pages: EditorPage[]; title: (page: EditorPage) => string; languages: Lang[]; busy: boolean; free: (slug: string) => string; wrong: (slug: string) => string;
  onMake: (titles: Words, slug: string, from: string | null) => void; onBack: () => void;
}) {
  const [titles, setTitles] = useState<Words>({});
  const [typed, setTyped] = useState<string | null>(null);
  const [from, setFrom] = useState('');
  const slug = typed ?? free(titles.en?.trim() ? slugFromName(titles.en) : 'page'), bad = typed === null ? '' : wrong(slug), names = written(titles);
  return (
    <form className="se-form" onSubmit={(e) => { e.preventDefault(); if (!bad && names[languages[0]!]) onMake(names, slug, from || null); }}>
      <h3>{t('صفحة جديدة')}</h3>
      <div className="se-field" role="group" aria-label={t('اسم الصفحة')}><span className="se-label">{t('اسم الصفحة')}</span><NameInputs titles={titles} languages={languages} onChange={setTitles} /></div>
      <AddressInput value={slug} bad={bad} onChange={setTyped} />
      <label className="se-field"><span className="se-label">{t('تبدأ من')}</span>
        <select className="se-input" value={from} onChange={(e) => setFrom(e.target.value)}>
          <option value="">{t('صفحة فاضية')}</option>
          <optgroup label={t('نسخة من')}>{pages.map((page) => <option key={page.id} value={page.id}>{title(page)}</option>)}</optgroup>
        </select></label>
      <div className="se-row"><button type="submit" className="mz-btn primary" disabled={busy || !!bad || !names[languages[0]!]}>{t('اعمل الصفحة')}</button>
        <button type="button" className="mz-btn ghost" onClick={onBack}>{t('رجوع')}</button></div>
    </form>
  );
}
