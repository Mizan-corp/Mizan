// The page being edited: each change is on screen at once and saved by itself a moment later, one save at a time, with
// undo and redo. `version` goes up with every save, for the preview to put the new draft on.
import { useCallback, useEffect, useRef, useState } from 'react';
import { SiteApiError } from '../../studio/sitePages';
import { EditorError, type EditorClient } from './api';
import { isSectionsPage, type SiteDocument, type SiteSheet } from './document';
import type { Problem } from './problems';

const PAUSE_MS = 350;
const SAME_EDIT_MS = 1200; // typing in one field is one step back, not one per letter
const STEPS = 100;

export type SaveState = 'saved' | 'saving' | 'failed' | 'elsewhere';
type Held = SiteDocument | SiteSheet;
export type Draft = {
  /** The document being edited: a page or a part of every page, or what belongs to the whole site. */
  doc: SiteDocument | null; sheet: SiteSheet | null; loading: 'loading' | 'ready' | 'failed' | 'older'; save: SaveState; refused: Problem[]; version: number;
  edit: (next: Held, field?: string) => void; undo?: () => void; redo?: () => void; retry: () => void; reload: () => void; settle: () => Promise<boolean>;
};

export function useDraft(client: EditorClient, pageId: string | null): Draft {
  const [held, setDoc] = useState<Held | null>(null);
  const [of, setOf] = useState<string | null>(null); // the page `held` is
  const [loading, setLoading] = useState<Draft['loading']>('loading');
  const [save, setSave] = useState<SaveState>('saved');
  const [refused, setRefused] = useState<Problem[]>([]);
  const [version, setVersion] = useState(0);
  const [steps, setSteps] = useState<{ back: Held[]; ahead: Held[] }>({ back: [], ahead: [] });
  const work = useRef({ page: '', token: '', doc: null as Held | null, dirty: false, running: false, timer: 0, field: '', at: 0 });

  const run = useCallback(async () => {
    const w = work.current;
    if (w.running || !w.dirty || !w.doc) return;
    w.running = true;
    w.dirty = false;
    const page = w.page;
    setSave('saving');
    try {
      const kept = await client.save(page, w.doc, w.token);
      if (work.current.page !== page) return;
      w.token = kept.edit_token;
      setRefused([]);
      setSave(w.dirty ? 'saving' : 'saved');
      setVersion((n) => n + 1);
    } catch (error) {
      if (work.current.page !== page) return;
      w.dirty = true;
      setRefused(error instanceof EditorError ? error.problems : []);
      setSave(error instanceof SiteApiError && error.isConflict ? 'elsewhere' : 'failed');
      return;
    } finally {
      w.running = false;
    }
    if (w.dirty) void run();
  }, [client]);

  const put = useCallback((next: Held) => {
    const w = work.current;
    w.doc = next;
    w.dirty = true;
    setDoc(next);
    window.clearTimeout(w.timer);
    w.timer = window.setTimeout(() => void run(), PAUSE_MS);
  }, [run]);

  const load = useCallback(async () => {
    if (!pageId) return;
    const w = work.current;
    window.clearTimeout(w.timer);
    Object.assign(w, { page: pageId, doc: null, dirty: false, field: '', token: '' });
    setDoc(null);
    setLoading('loading');
    setSteps({ back: [], ahead: [] });
    setSave('saved');
    setRefused([]);
    try {
      const page = await client.page(pageId);
      if (w.page !== pageId) return;
      const tree = page.draft_tree ?? page.published_tree;
      if (!isSectionsPage(tree) && page.kind !== 'site') return setLoading('older');
      w.token = page.edit_token;
      w.doc = tree as Held;
      setDoc(tree as Held);
      setOf(pageId);
      setLoading('ready');
    } catch {
      if (w.page === pageId) setLoading('failed');
    }
  }, [client, pageId]);
  useEffect(() => { void load(); }, [load]);

  // Leaving the page or the screen sends what is still waiting.
  useEffect(() => () => { window.clearTimeout(work.current.timer); void run(); }, [run, pageId]);
  useEffect(() => {
    const stay = (event: BeforeUnloadEvent) => { if (work.current.dirty || work.current.running) event.preventDefault(); };
    window.addEventListener('beforeunload', stay);
    return () => window.removeEventListener('beforeunload', stay);
  }, []);

  const edit = useCallback((next: Held, field = '') => {
    const w = work.current, was = w.doc;
    if (!was || next === was) return;
    const now = Date.now(), same = field !== '' && field === w.field && now - w.at < SAME_EDIT_MS;
    Object.assign(w, { field, at: now });
    setSteps((s) => ({ back: same ? s.back : [...s.back, was].slice(-STEPS), ahead: [] }));
    put(next);
  }, [put]);

  /** Everything typed is on the server: before a publish. */
  const settle = useCallback(async () => {
    window.clearTimeout(work.current.timer);
    for (let n = 0; n < 50 && (work.current.dirty || work.current.running); n++) {
      if (work.current.running) await new Promise((go) => window.setTimeout(go, 100));
      else {
        await run();
        if (work.current.dirty) return false;
      }
    }
    return !work.current.dirty && !work.current.running;
  }, [run]);

  const step = (from: 'back' | 'ahead') => {
    const to = steps[from].at(-1), was = work.current.doc;
    if (!to || !was) return;
    work.current.field = '';
    const rest = steps[from].slice(0, -1);
    setSteps(from === 'back' ? { back: rest, ahead: [...steps.ahead, was] } : { back: [...steps.back, was], ahead: rest });
    put(to);
  };
  const now = of === pageId ? held : null, doc = isSectionsPage(now) ? now : null;
  return {
    doc, sheet: now && !doc ? (now as SiteSheet) : null, loading: loading === 'ready' && !now ? 'loading' : loading, save, refused, version, edit, settle, retry: () => void run(), reload: () => void load(),
    undo: steps.back.length ? () => step('back') : undefined, redo: steps.ahead.length ? () => step('ahead') : undefined,
  };
}
