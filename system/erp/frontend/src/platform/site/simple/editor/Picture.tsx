// A picture the site itself draws, in its own theme: a section in another layout, a ready-made one, or the page in another theme.
import { createContext, useContext, useEffect, useRef, useState } from 'react';

const WIDTH = 1280, HEIGHT = 720;
/** The address of the page's own pictures (`<preview>/<page id>/section`) and their language; empty until the preview is there. */
export const PictureContext = createContext<{ at: string; lang: string; version: number }>({ at: '', lang: 'ar', version: 0 });

export default function Picture(what: { section: string; variant: string } | { type: string; preset: string } | { theme: string }) {
  const { at, lang, version } = useContext(PictureContext);
  const box = useRef<HTMLSpanElement | null>(null);
  const [scale, setScale] = useState(0);
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const watch = new ResizeObserver(() => setScale(el.clientWidth / WIDTH));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  const src = `${at}?${new URLSearchParams({ lang, ...what, ...('type' in what ? {} : { v: String(version) }) })}`;
  return (
    <span className="se-picture" ref={box} aria-hidden="true" style={{ aspectRatio: `${WIDTH}/${HEIGHT}` }} dir="ltr">
      {at && scale > 0 && <iframe title="" tabIndex={-1} loading="lazy" src={src} style={{ width: WIDTH, height: HEIGHT, transform: `scale(${scale})` }} />}
    </span>
  );
}
