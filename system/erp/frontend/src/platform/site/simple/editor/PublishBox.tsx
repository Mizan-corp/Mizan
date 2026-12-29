// «انشر»: what is missing and what can wait first, then every change of the site in one press (POST /site/publish), or none of them.
import { useCallback, useEffect, useRef, useState } from 'react';
import { t } from '../simpleStrings';
import { EditorError, type EditorClient, type PublishCheck } from './api';
import type { Said, Problem } from './problems';

type State = 'checking' | 'ask' | 'busy' | 'done' | 'nothing' | 'failed';

export default function PublishBox({ client, settle, page, say, onOpen, onGoogle, onClose }: {
  client: EditorClient; settle: () => Promise<boolean>; page: (id: string) => string; say: (problem: Problem) => Said;
  onOpen: (problem: Problem) => void; onGoogle: () => void; onClose: () => void;
}) {
  const [state, setState] = useState<State>('checking');
  const [found, setFound] = useState<PublishCheck | null>(null);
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
    try {
      setState((await client.publish()).result === 'published' ? 'done' : 'nothing');
    } catch (error) {
      if (!(error instanceof EditorError && error.problems.length)) return setState('failed');
      const { problems } = error;
      setFound((was) => ({ documents: [], search_engines: true, ...was, problems }));
      setState('ask');
    }
  }
  const over = state === 'done' || state === 'nothing', asking = state === 'ask' || state === 'busy';
  const must = (found?.problems ?? []).filter((p) => p.level !== 'can_wait'), later = (found?.problems ?? []).filter((p) => p.level === 'can_wait');
  const list = (problems: Problem[]) => (
    <ul className="se-missing">
      {problems.map((problem, n) => {
        const { where, what } = say(problem);
        return (
          <li key={n}><button type="button" onClick={() => onOpen(problem)}>
            <b><bdi>{[problem.document && page(problem.document.id), where].filter(Boolean).join(' · ')}</bdi></b><span>{what}</span>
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
      {asking && (must.length ? <>{list(must)}</> : <p>{t('كل اللي عدّلته في موقعك هينزل للناس مرة واحدة، وكل صفحة ما أخفيتهاش هتبقى ظاهرة لأي حد.')}</p>)}
      {asking && later.length > 0 && <><h3>{t('ممكن تستنى')}</h3>{list(later)}</>}
      {(asking || over) && found && !found.search_engines && (
        <p className="se-hint">{t('موقعك مش ظاهر في جوجل.')} <button type="button" className="se-text-button" onClick={onGoogle}>{t('غيّرها')}</button></p>
      )}
      <div className="se-row">
        {asking && !must.length && <button type="button" className="mz-btn primary" disabled={state === 'busy'} onClick={() => void publish()}>{state === 'busy' ? t('بننشر…') : t('انشر')}</button>}
        {(state === 'failed' || (asking && must.length > 0)) && <button type="button" className="mz-btn primary" onClick={() => void look()}>{t('راجع تاني')}</button>}
        <button type="button" className="mz-btn ghost" onClick={onClose}>{over ? t('تمام') : t('مش دلوقتي')}</button>
      </div>
    </dialog>
  );
}
