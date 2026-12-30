// The older versions of the page that is open, drawn beside the list as they were (PLAN M1-34). One comes back as an edit of
// the draft, which «تراجع» undoes; visitors get it at the next «انشر».
import { useEffect, useMemo, useRef, useState } from 'react';
import { t, tf } from '../simpleStrings';
import type { EditorClient, Version } from './api';
import type { Lang } from './document';
import Preview, { type Shown } from './Preview';
import type { PreviewAddress } from './usePreviewAddress';

const NUMBERS = 'nu-latn'; // digits as everywhere else in the app

export default function HistoryBox({ client, documentId, pageId, name, page, address, lang, shown, ui, settle, onBack, onDiscarded, onClose }: {
  client: EditorClient; documentId: string; pageId: string; name: string; page: (id: string) => string; address: PreviewAddress; lang: Lang; shown: Shown; ui: Lang;
  settle: () => Promise<boolean>; onBack: (tree: unknown) => void; onDiscarded: () => void; onClose: () => void;
}) {
  const [versions, setVersions] = useState<Version[] | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [state, setState] = useState<'ready' | 'busy' | 'failed'>('ready');
  const [unpublished, setUnpublished] = useState<string[] | null>(null); // the documents «رجّع الموقع كله» would change
  const box = useRef<HTMLDialogElement | null>(null);
  useEffect(() => { box.current?.showModal?.(); }, []);
  useEffect(() => {
    let gone = false;
    void settle().then(() => client.versions(documentId)).then((items) => { if (!gone) { setVersions(items); setPicked(items[0]?.id ?? null); } }, () => { if (!gone) setState('failed'); });
    return () => { gone = true; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client, documentId]);

  const days = useMemo(() => {
    const locale = `${ui === 'ar' ? 'ar-EG' : 'en-GB'}-u-${NUMBERS}`;
    const day = new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long' }), time = new Intl.DateTimeFormat(locale, { hour: 'numeric', minute: '2-digit', hour12: true });
    const out: [string, (Version & { time: string })[]][] = [];
    for (const version of versions ?? []) {
      const at = new Date(version.at), says = day.format(at);
      if (out.at(-1)?.[0] !== says) out.push([says, []]);
      out.at(-1)![1].push({ ...version, time: time.format(at) });
    }
    return out;
  }, [versions, ui]);
  const all = days.flatMap(([day, items]) => items.map((v) => ({ ...v, day })));
  const now = all.find((v) => v.id === picked);
  const what = (v: Version) => (v.live ? t('المنشور دلوقتي') : v.kind === 'published' ? t('اتنشرت') : t('مسودة'));

  async function work(step: () => Promise<unknown>) {
    setState('busy');
    try { await step(); setState('ready'); } catch { setState('failed'); }
  }
  const bringBack = () => work(async () => {
    const tree = await client.version(documentId, picked!);
    await client.keepVersion(documentId);
    onBack(tree);
  });
  const ask = () => work(async () => { await settle(); setUnpublished((await client.check()).documents.map((d) => d.id)); });
  const discard = () => work(async () => { await client.discard(); onDiscarded(); });
  const names = (unpublished ?? []).map(page).filter(Boolean);

  return (
    <dialog className="se-dialog is-wide se-history" ref={box} aria-labelledby="se-history" onClose={onClose}>
      <div className="se-dialog-head">
        <h2 id="se-history">{tf('النسخ القديمة: {name}', { name })}</h2>
        <button type="button" className="mz-btn ghost" onClick={onClose}>{t('اقفل')}</button>
      </div>
      {state === 'failed' && <p role="alert">{t('ما نفعش. جرّب تاني، واللي كتبته محفوظ.')}</p>}
      {!versions && state !== 'failed' && <p role="status">{t('بنفتح النسخ…')}</p>}
      {versions && !versions.length && <p>{t('لسه مفيش نسخ قديمة. كل مرة تنشر هتلاقي نسخة هنا، ومعاها المسودات وانت بتعدّل.')}</p>}
      {!!versions?.length && (
        <div className="se-versions">
          <div className="se-version-days">
            {days.map(([day, items]) => (
              <section key={day}><h3>{day}</h3>
                <ul>{items.map((v) => (
                  <li key={v.id}><button type="button" className="se-version" aria-pressed={picked === v.id} onClick={() => setPicked(v.id)}>
                    <b>{v.time}</b><span className={v.live ? 'is-live' : undefined}>{what(v)}{v.by && <> · <bdi>{v.by}</bdi></>}</span>
                  </button></li>
                ))}</ul>
              </section>
            ))}
          </div>
          {now && <div className="se-version-shown">
            <Preview address={address} pageId={pageId} lang={lang} shown={shown} selected={null} version={0} onPick={() => {}} old={now.id} />
            <div className="se-row">
              <button type="button" className="mz-btn primary" disabled={state === 'busy'} onClick={() => void bringBack()}>{t('رجّع النسخة دي')}</button>
              <p>{t('بترجع في المسودة بس. الزوار هيشوفوها لما تنشر.')}</p>
            </div>
          </div>}
        </div>
      )}
      <div className="se-discard">
        {unpublished === null ? <button type="button" className="se-text-button" disabled={state === 'busy'} onClick={() => void ask()}>{t('رجّع الموقع كله زي ما هو منشور')}</button>
          : !names.length ? <p role="status">{t('مفيش تعديلات مش منشورة.')}</p>
          : <>
            <p>{tf('التعديلات اللي ما اتنشرتش هتتشال من: {names}. وهتفضل موجودة في النسخ القديمة.', { names: names.join(ui === 'ar' ? '، ' : ', ') })}</p>
            <div className="se-row">
              <button type="button" className="mz-btn primary" disabled={state === 'busy'} onClick={() => void discard()}>{t('رجّع الموقع')}</button>
              <button type="button" className="mz-btn ghost" onClick={() => setUnpublished(null)}>{t('سيبه زي ما هو')}</button>
            </div>
          </>}
      </div>
    </dialog>
  );
}
