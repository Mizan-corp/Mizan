// «انشر»: every change of the site in one press (POST /site/publish), or none of them and the list of what is missing.
import { useEffect, useRef, useState } from 'react';
import { t } from '../simpleStrings';
import { EditorError, type EditorClient } from './api';
import type { Said, Problem } from './problems';

type State = { at: 'ask' | 'busy' | 'done' | 'nothing' | 'failed' } | { at: 'missing'; problems: Problem[] };

export default function PublishBox({ client, settle, page, say, onOpen, onClose }: {
  client: EditorClient; settle: () => Promise<boolean>; page: (id: string) => string; say: (problem: Problem) => Said;
  onOpen: (problem: Problem) => void; onClose: () => void;
}) {
  const [state, setState] = useState<State>({ at: 'ask' });
  const box = useRef<HTMLDialogElement | null>(null);
  useEffect(() => { box.current?.showModal?.(); }, []);
  async function publish() {
    setState({ at: 'busy' });
    try {
      if (!(await settle())) return setState({ at: 'failed' });
      setState({ at: (await client.publish()).result === 'published' ? 'done' : 'nothing' });
    } catch (error) {
      setState(error instanceof EditorError && error.problems.length ? { at: 'missing', problems: error.problems } : { at: 'failed' });
    }
  }
  const over = state.at === 'done' || state.at === 'nothing';
  return (
    <dialog className="se-dialog" ref={box} aria-labelledby="se-publish" onCancel={onClose} onClose={onClose}>
      <h2 id="se-publish">{state.at === 'done' ? t('اتنشر') : state.at === 'missing' ? t('في حاجات ناقصة، ومفيش حاجة اتنشرت') : t('تنشر التعديلات؟')}</h2>
      {state.at === 'ask' || state.at === 'busy' ? <p>{t('كل اللي عدّلته في صفحات موقعك هينزل للناس مرة واحدة.')}</p> : null}
      {state.at === 'done' && <p>{t('الناس شايفة آخر نسخة من موقعك دلوقتي.')}</p>}
      {state.at === 'nothing' && <p>{t('مفيش تعديلات جديدة: اللي على موقعك هو آخر نسخة.')}</p>}
      {state.at === 'failed' && <p role="alert">{t('ما اتنشرش، وموقعك زي ما هو. حاول تاني.')}</p>}
      {state.at === 'missing' && (
        <ul className="se-missing">
          {state.problems.map((problem, n) => {
            const { where, what } = say(problem);
            return (
              <li key={n}><button type="button" onClick={() => onOpen(problem)}>
                <b><bdi>{[problem.document && page(problem.document.id), where].filter(Boolean).join(' · ')}</bdi></b><span>{what}</span>
              </button></li>
            );
          })}
        </ul>
      )}
      <div className="se-row">
        {!over && <button type="button" className="mz-btn primary" disabled={state.at === 'busy'} onClick={() => void publish()}>
          {state.at === 'busy' ? t('بننشر…') : state.at === 'ask' ? t('انشر') : t('انشر تاني')}</button>}
        <button type="button" className="mz-btn ghost" onClick={onClose}>{over ? t('تمام') : t('مش دلوقتي')}</button>
      </div>
    </dialog>
  );
}
