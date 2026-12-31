// The page as visitors will get it, on a computer and on a phone, from the site's own host (POST /site/preview). It talks
// to the page only by messages (system/site-runtime, `editor-bridge`): the page is another origin and reads nothing here.
import { useCallback, useEffect, useRef, useState } from 'react';
import type { Lang } from './document';
import type { PreviewAddress } from './usePreviewAddress';
import { t } from '../simpleStrings';

const SCREENS = { computer: { width: 1280, height: 800 }, phone: { width: 390, height: 844 } } as const;
type Screen = keyof typeof SCREENS;
export type Shown = 'both' | Screen;
const SLOW_MS = 12_000;

type Props = {
  address: PreviewAddress; pageId: string; lang: Lang; shown: Shown; selected: string | null; version: number;
  onPick: (section: string | null) => void;
  /** An older version of the page, or of a part of every page, in the place of its draft. */
  old?: string;
};

/** One screen, drawn at its real width and scaled to the room it has. */
function Frame({ screen, src, title, room, register }: {
  screen: Screen; src: string; title: string; room: { width: number; height: number }; register: (screen: Screen, frame: HTMLIFrameElement | null) => void;
}) {
  const { width } = SCREENS[screen];
  const scale = Math.min(1, room.width / width);
  const ref = useCallback((el: HTMLIFrameElement | null) => register(screen, el), [register, screen]);
  const height = Math.max(320, screen === 'phone' ? Math.min(room.height, SCREENS.phone.height * scale) : room.height);
  return (
    <div className={`se-frame is-${screen}`} dir="ltr" style={{ width: width * scale, height }}>
      <iframe ref={ref} title={title} src={src} style={{ width, height: height / scale, transform: `scale(${scale})` }} />
    </div>
  );
}

export default function Preview({ address, pageId, lang, shown, selected, version, onPick, old }: Props) {
  const [state, setState] = useState<'opening' | 'ready' | 'failed'>('opening');
  const [room, setRoom] = useState({ width: 0, height: 0 });
  const box = useRef<HTMLDivElement | null>(null);
  const frames = useRef<Partial<Record<Screen, HTMLIFrameElement | null>>>({});
  const opened = useRef<Partial<Record<Screen, number>>>({}); // the last draft saved when each screen began to open
  const register = useCallback((screen: Screen, frame: HTMLIFrameElement | null) => {
    frames.current[screen] = frame;
    if (frame) opened.current[screen] = now.current.version;
  }, []);
  const pick = useRef(onPick);
  pick.current = onPick;
  const now = useRef({ selected, version });
  now.current = { selected, version };

  const { base, again } = address;
  const site = base ? new URL(base).origin : '';
  const tell = useCallback((message: object, only?: MessageEventSource | null) => {
    for (const frame of Object.values(frames.current)) {
      if (frame?.contentWindow && site && (!only || only === frame.contentWindow)) frame.contentWindow.postMessage({ mz: 'editor', ...message }, site);
    }
  }, [site]);
  useEffect(() => {
    const hear = (event: MessageEvent) => {
      const screen = (Object.keys(frames.current) as Screen[]).find((s) => frames.current[s]?.contentWindow === event.source);
      if (!screen || !event.source || event.origin !== site || event.data?.mz !== 'preview') return;
      if (event.data.at === 'ready') {
        setState('ready');
        // A draft saved while it was opening: nothing in it could hear that yet.
        if (opened.current[screen] !== now.current.version) {
          opened.current[screen] = now.current.version;
          tell({ do: 'refresh' }, event.source);
        }
        if (now.current.selected) tell({ do: 'show', section: now.current.selected }, event.source);
      } else if (event.data.at === 'pick') {
        pick.current(typeof event.data.section === 'string' ? event.data.section : null);
      } else if (event.data.at === 'failed') {
        setState('failed');
      }
    };
    window.addEventListener('message', hear);
    return () => window.removeEventListener('message', hear);
  }, [site, tell]);
  useEffect(() => { tell({ do: 'show', section: selected }); }, [selected, tell]);
  useEffect(() => { if (version) tell({ do: 'refresh' }); }, [version, tell]);

  // A frame of another origin never says that it failed: a page that doesn't answer in time did.
  useEffect(() => setState('opening'), [base, pageId, lang, old]);
  useEffect(() => { if (address.failed) setState('failed'); }, [address.failed]);
  useEffect(() => {
    if (state !== 'opening' || !base) return;
    const timer = window.setTimeout(() => setState('failed'), SLOW_MS);
    return () => window.clearTimeout(timer);
  }, [state, base, pageId, lang, old]);

  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const watch = new ResizeObserver(() => setRoom({ width: el.clientWidth, height: el.clientHeight }));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  const src = base ? `${base}/${pageId}?lang=${lang}${old ? `&version=${old}` : ''}` : '';
  const phone = shown === 'both' ? Math.min(SCREENS.phone.width, room.width * 0.3) : Math.min(SCREENS.phone.width, room.width);
  return (
    <div className="se-stage" ref={box} aria-busy={state === 'opening'}>
      {src && room.width > 0 && (
        <>
          {shown !== 'phone' && <Frame key={`c${src}`} screen="computer" src={src} title={t('المعاينة على الكمبيوتر')} register={register}
            room={{ width: shown === 'both' ? room.width - phone - 16 : room.width, height: room.height }} />}
          {shown !== 'computer' && <Frame key={`p${src}`} screen="phone" src={src} title={t('المعاينة على الموبايل')} register={register} room={{ width: phone, height: room.height }} />}
        </>
      )}
      {state === 'opening' && <p className="se-note" role="status">{t('بنفتح المعاينة…')}</p>}
      {state === 'failed' && (
        <div className="se-note is-bad" role="alert">
          <p>{t('المعاينة ما فتحتش. اللي كتبته محفوظ.')}</p>
          <button type="button" className="mz-btn ghost" onClick={() => { setState('opening'); again(); }}>{t('افتحها تاني')}</button>
        </div>
      )}
    </div>
  );
}
