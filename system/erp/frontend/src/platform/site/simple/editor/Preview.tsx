// The page as visitors will get it, on a computer and on a phone, from the site's own host (POST /site/preview). It talks
// to the page only by messages (system/site-runtime, `editor-bridge`): the page is another origin and reads nothing here.
import { useCallback, useEffect, useRef, useState } from 'react';
import type { EditorClient, Preview as Address } from './api';
import type { Lang } from './document';
import { t } from '../simpleStrings';

const SCREENS = { computer: { width: 1280, height: 800 }, phone: { width: 390, height: 844 } } as const;
type Screen = keyof typeof SCREENS;
export type Shown = 'both' | Screen;
const SLOW_MS = 12_000;

type Props = {
  client: EditorClient; pageId: string; lang: Lang; shown: Shown; selected: string | null; version: number;
  onPick: (section: string | null) => void;
};

/** One screen, drawn at its real width and scaled to the room it has. */
function Frame({ screen, src, title, room, register }: {
  screen: Screen; src: string; title: string; room: { width: number; height: number }; register: (screen: Screen, frame: HTMLIFrameElement | null) => void;
}) {
  const { width } = SCREENS[screen];
  const scale = Math.min(1, room.width / width);
  const height = Math.max(320, screen === 'phone' ? Math.min(room.height, SCREENS.phone.height * scale) : room.height);
  return (
    <div className={`se-frame is-${screen}`} dir="ltr" style={{ width: width * scale, height }}>
      <iframe ref={(el) => register(screen, el)} title={title} src={src} style={{ width, height: height / scale, transform: `scale(${scale})` }} />
    </div>
  );
}

export default function Preview({ client, pageId, lang, shown, selected, version, onPick }: Props) {
  const [address, setAddress] = useState<Address | null>(null);
  const [state, setState] = useState<'opening' | 'ready' | 'failed'>('opening');
  const [room, setRoom] = useState({ width: 0, height: 0 });
  const box = useRef<HTMLDivElement | null>(null);
  const frames = useRef<Partial<Record<Screen, HTMLIFrameElement | null>>>({});
  const register = useCallback((screen: Screen, frame: HTMLIFrameElement | null) => { frames.current[screen] = frame; }, []);
  const pick = useRef(onPick);
  pick.current = onPick;
  const now = useRef({ selected });
  now.current = { selected };

  const open = useCallback(() => {
    setState('opening');
    client.preview().then(setAddress, () => setState('failed'));
  }, [client]);
  useEffect(open, [open]);
  // The address runs out; a new one is asked for before that.
  useEffect(() => {
    if (!address) return;
    const timer = window.setTimeout(open, Math.max(1, address.minutes - 5) * 60_000);
    return () => window.clearTimeout(timer);
  }, [address, open]);

  const site = address ? new URL(address.base).origin : '';
  const tell = useCallback((message: object, only?: MessageEventSource | null) => {
    for (const frame of Object.values(frames.current)) {
      if (frame?.contentWindow && site && (!only || only === frame.contentWindow)) frame.contentWindow.postMessage({ mz: 'editor', ...message }, site);
    }
  }, [site]);
  useEffect(() => {
    const hear = (event: MessageEvent) => {
      const own = Object.values(frames.current).some((frame) => frame && frame.contentWindow === event.source);
      if (!own || event.origin !== site || event.data?.mz !== 'preview') return;
      if (event.data.at === 'ready') {
        setState('ready');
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
  useEffect(() => { if (address) setState('opening'); }, [address, pageId, lang]);
  useEffect(() => {
    if (state !== 'opening' || !address) return;
    const timer = window.setTimeout(() => setState('failed'), SLOW_MS);
    return () => window.clearTimeout(timer);
  }, [state, address, pageId, lang]);

  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const watch = new ResizeObserver(() => setRoom({ width: el.clientWidth, height: el.clientHeight }));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  const src = address ? `${address.base}/${pageId}?lang=${lang}` : '';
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
          <button type="button" className="mz-btn ghost" onClick={open}>{t('افتحها تاني')}</button>
        </div>
      )}
    </div>
  );
}
