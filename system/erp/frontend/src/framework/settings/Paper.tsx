import { type ReactNode, type RefObject, useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

const PX = 96 / 25.4; // a millimetre on the screen

export interface PaperPage { html: string; /** Millimetres; a roll has no height: it is as long as what is on it. */ width: number; height?: number | null }
interface Sheet extends PaperPage { id: number; px?: number }

/** A printed page as it is on its paper, smaller when it is wider than `max` pixels. Its scripts don't run.
 * What comes next is laid out unseen and then takes its place, so that nothing blinks while one types. */
export function Paper({ page, title, max = 330, printing }: {
  page: PaperPage; title: string; max?: number;
  /** Given what prints the page that is showing. */
  printing?: RefObject<(() => void) | null>;
}) {
  const [sheets, setSheets] = useState<Sheet[]>(() => [{ ...page, id: 0 }]);
  const count = useRef(0), frames = useRef(new Map<number, HTMLIFrameElement>());
  useEffect(() => {
    setSheets((old) => {
      const last = old[old.length - 1];
      if (last.html === page.html && last.width === page.width) return old;
      return [...old.filter((s) => s.px).slice(-1), { ...page, id: ++count.current }];
    });
  }, [page]);

  const measure = async (sheet: Sheet, frame: HTMLIFrameElement) => {
    const doc = frame.contentDocument;
    if (!doc?.body) return;
    await doc.fonts?.ready; // they change how long it is
    const px = Math.ceil(Math.max(doc.body.getBoundingClientRect().height, (sheet.height ?? 0) * PX));
    const size = doc.getElementById("page"); // a roll is cut after its page
    if (size && !sheet.height) size.textContent = `@page{size:${sheet.width}mm ${Math.max(Math.ceil(px / PX) + 1, sheet.width + 1)}mm;margin:0}`;
    setSheets((old) => old.filter((s) => s.id >= sheet.id).map((s) => (s.id === sheet.id ? { ...s, px } : s)));
  };
  const showing = sheets.find((s) => s.px);
  useEffect(() => {
    if (printing) printing.current = showing ? () => frames.current.get(showing.id)?.contentWindow?.print() : null;
  }, [printing, showing]);

  const scale = (s: Sheet) => Math.min(1, max / (s.width * PX));
  return (
    <div dir="ltr" className={cn("relative overflow-hidden bg-white shadow-[0_1px_2px_rgb(53_21_29/0.18)] transition-opacity", !showing && "opacity-0")}
      style={showing ? { width: showing.width * PX * scale(showing), height: showing.px! * scale(showing) } : { width: Math.min(max, page.width * PX), height: 320 }}>
      {sheets.map((s) => (
        <iframe key={s.id} title={title} srcDoc={s.html} tabIndex={-1} sandbox="allow-same-origin allow-modals" aria-hidden={s !== showing || undefined}
          ref={(el) => { if (el) frames.current.set(s.id, el); else frames.current.delete(s.id); }}
          onLoad={(e) => void measure(s, e.currentTarget)}
          className={cn("absolute inset-0 origin-top-left border-0 bg-white", s !== showing && "invisible")}
          style={{ width: s.width * PX, height: s.px ?? 10, transform: `scale(${scale(s)})` }} />
      ))}
    </div>
  );
}

/** Where the paper lies. */
export function Desk({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("grid justify-items-center overflow-auto rounded-lg bg-secondary py-5.5", className)}>{children}</div>;
}

/** One of two or three ways to look at the same thing. */
export function Ways<T extends string>({ label, ways, value, onChange }: { label: string; ways: { value: T; label: string; lang?: string }[]; value: T; onChange: (value: T) => void }) {
  return (
    <div role="group" aria-label={label} className="inline-flex overflow-hidden rounded-lg border border-[color-mix(in_srgb,var(--foreground)_50%,var(--card))] bg-card">
      {ways.map((w) => (
        <button key={w.value} type="button" lang={w.lang} aria-pressed={value === w.value} onClick={() => onChange(w.value)}
          className="min-h-11 border-s border-border px-3 text-[13px] first:border-s-0 aria-pressed:bg-secondary aria-pressed:font-medium aria-pressed:text-primary focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring md:min-h-9">
          {w.label}
        </button>
      ))}
    </div>
  );
}

/** A paper roll of `mm`, drawn. */
export function Roll({ mm }: { mm: number }) {
  return (
    <span aria-hidden className="flex h-14 shrink-0 flex-col items-center gap-[9px] border border-current border-t-4 pt-3.5 opacity-75" style={{ width: mm * 0.55 }}>
      {[0, 1, 2, 3].map((i) => <span key={i} className="h-px w-3/5 bg-current" />)}
    </span>
  );
}
