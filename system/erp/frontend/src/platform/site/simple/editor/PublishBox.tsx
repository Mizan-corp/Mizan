// «انشر»: what is missing, which pages go public for the first time and what can wait, then every change of the site in one press
// (POST /site/publish), or none of them.
import { useCallback, useEffect, useRef, useState } from 'react';
import { t, tf } from '../simpleStrings';
import { EditorError, type EditorClient, type LeftOut, type PublishCheck } from './api';
import { pick, type Lang } from './document';
import type { Said, Problem } from './problems';

type State = 'checking' | 'ask' | 'busy' | 'done' | 'nothing' | 'failed';

export default function PublishBox({ client, ui, address, settle, page, homeId, say, onHide, onOpen, onGoogle, onClose }: {
  client: EditorClient; ui: Lang; address: string; settle: () => Promise<boolean>; page: (id: string) => string; homeId: string | null; say: (problem: Problem) => Said;
  onHide: (id: string) => Promise<unknown>;
  onOpen: (problem: Problem) => void; onGoogle: () => void; onClose: () => void;
}) {
  const [state, setState] = useState<State>('checking');
  const [found, setFound] = useState<PublishCheck | null>(null);
  const [news, setNews] = useState(false); // another page would go public since the list was drawn
  const [shown, setShown] = useState<'live' | 'waits' | 'failed' | null>(null); // what the last «اعرضها في الموقع» did
  const box = useRef<HTMLDialogElement | null>(null);
  const look = useCallback(async () => {
    setState('checking');
    try {
      if (!(await settle())) return setState('failed');
      const check = await client.check();
      setFound(check);
      setState(check.documents.length ? 'ask' : 'nothing');
    } catch {
      setState('failed');
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client]);
  useEffect(() => { box.current?.showModal?.(); void look(); }, [look]);
  async function publish() {
    setState('busy');
    setNews(false);
    try {
      setState((await client.publish(first.map((p) => p.id))).result === 'published' ? 'done' : 'nothing');
    } catch (error) {
      if (error instanceof EditorError && error.status === 409) { setNews(true); return void look(); }
      if (!(error instanceof EditorError && error.problems.length)) return setState('failed');
      const { problems } = error;
      setFound((was) => ({ documents: [], first_shown: [], search_engines: true, ...was, problems }));
      setState('ask');
    }
  }
  async function hide(id: string) {
    setState('checking');
    try { await onHide(id); } catch { return setState('failed'); }
    void look();
  }
  async function show(left: LeftOut) {
    setState('checking');
    try { await client.showLeftOut(left); setShown(left.live ? 'live' : 'waits'); } catch { setShown('failed'); }
    void look();
  }
  const first = found?.first_shown ?? [];
  const over = state === 'done' || state === 'nothing', asking = state === 'ask' || state === 'busy';
  const must = (found?.problems ?? []).filter((p) => p.level !== 'can_wait'), later = (found?.problems ?? []).filter((p) => p.level === 'can_wait');
  const list = (problems: Problem[]) => (
    <ul className="se-missing">
      {problems.map((problem, n) => {
        const { where, what } = say(problem);
        return (
          <li key={n}><button type="button" onClick={() => onOpen(problem)}>
            <b><bdi>{[problem.document && page(problem.document.id), where].filter(Boolean).join(' · ')}</bdi></b><span>{what}</span>
            <em>{t(/^sections\.\d/.test(problem.path) ? 'افتح القسم' : 'افتح')}</em>
          </button></li>
        );
      })}
    </ul>
  );
  return (
    <dialog className="se-dialog" ref={box} aria-labelledby="se-publish" aria-busy={state === 'checking' || state === 'busy'} onCancel={onClose} onClose={onClose}>
      <h2 id="se-publish">{state === 'done' ? t('اتنشر') : asking && must.length ? t('كمّل دول الأول') : t('تنشر التعديلات؟')}</h2>
      {state === 'checking' && <p role="status">{t('بنراجع الموقع…')}</p>}
      {state === 'done' && <p>{t('الناس شايفة آخر نسخة من موقعك دلوقتي.')}</p>}
      {state === 'nothing' && <p>{t('مفيش تعديلات جديدة: اللي على موقعك هو آخر نسخة.')}</p>}
      {state === 'failed' && <p role="alert">{t('ما اتنشرش، وموقعك زي ما هو. حاول تاني.')}</p>}
      {asking && (must.length ? <>{list(must)}</> : <p>{t('كل اللي عدّلته في موقعك هينزل للناس مرة واحدة.')}</p>)}
      {asking && first.length > 0 && (
        <>
          <h3>{t('صفحات هتظهر للناس لأول مرة')}</h3>
          {news && <p role="alert">{t('القايمة اتغيّرت. راجعها وانشر تاني.')}</p>}
          <ul className="se-firsts">
            {first.map(({ id, slug, empty }) => (
              <li key={id}><b><bdi>{page(id) || slug}</bdi></b><small dir="ltr">{id === homeId ? '/' : `/${slug}`}</small>{empty && <em>{t('لسه فاضية')}</em>}
                {id !== homeId && <button type="button" className="mz-btn ghost" disabled={state === 'busy'} aria-label={tf('سيب «{name}» مخفية', { name: page(id) || slug })} onClick={() => void hide(id)}>{t('سيبها مخفية')}</button>}</li>
            ))}
          </ul>
        </>
      )}
      {asking && later.length > 0 && <><h3>{t('ممكن تستنى')}</h3>{list(later)}</>}
      {(asking || state === 'nothing') && shown && <p role={shown === 'failed' ? 'alert' : 'status'}>{t(shown === 'failed' ? 'ما ظهرتش. حاول تاني.' : shown === 'live' ? 'بقت ظاهرة على موقعك.' : 'هتظهر للناس لما تنشر.')}</p>}
      {(asking || state === 'nothing') && !!found?.left_out?.length && (
        <ul className="se-firsts">
          {found.left_out.map((left) => (
            <li key={left.source}><b>{pick(left.line, ui)}</b>
              {left.can && <><small>{pick(left.detail, ui)}</small><button type="button" className="mz-btn ghost" disabled={state === 'busy'} onClick={() => void show(left)}>{t('اعرضها في الموقع')}</button></>}</li>
          ))}
        </ul>
      )}
      {(asking || over) && found && !found.search_engines && (
        <p className="se-hint">{t('موقعك مش ظاهر في جوجل.')} <button type="button" className="se-text-button" onClick={onGoogle}>{t('غيّرها')}</button></p>
      )}
      <div className="se-row">
        {asking && !must.length && <button type="button" className="mz-btn primary" disabled={state === 'busy'} onClick={() => void publish()}>{state === 'busy' ? t('بننشر…') : t('انشر')}</button>}
        {(state === 'failed' || (asking && must.length > 0)) && <button type="button" className="mz-btn primary" onClick={() => void look()}>{t('راجع تاني')}</button>}
        {over && address && <a className="mz-btn primary" href={address} target="_blank" rel="noopener">{t('افتح موقعك')}</a>}
        <button type="button" className="mz-btn ghost" onClick={onClose}>{over ? t('تمام') : t('مش دلوقتي')}</button>
      </div>
    </dialog>
  );
}
