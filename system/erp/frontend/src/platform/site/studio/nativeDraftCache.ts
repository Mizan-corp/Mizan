// An in-editor cache of unsaved work. The Studio's tree lives in React state only, so a
// reload, a crash, a stray navigation or a failed fetch used to drop a page body the author
// had never saved, with the undo stack gone with it. Every edit is mirrored here, keyed by
// page id, and the load path restores it (with its undo stack) instead of the last saved
// tree. It is cleared the moment a save is verified.
export type DraftCache = { key: string; tree: unknown; past: unknown[]; future: unknown[]; at: number };

const PREFIX = 'mizan.studio.draft.';
const MAX_CHARS = 2_000_000;

function store(): Storage | null {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return null;
    return window.sessionStorage;
  } catch {
    return null;
  }
}

export function writeDraft(pageId: string, draft: DraftCache): boolean {
  const s = store();
  if (!s || !pageId || !draft || typeof draft.key !== 'string' || !draft.key) return false;
  try {
    const body = JSON.stringify({ ...draft, at: Date.now() });
    if (body.length > MAX_CHARS) return false;
    s.setItem(PREFIX + pageId, body);
    return true;
  } catch {
    return false;
  }
}

export function readDraft(pageId: string): DraftCache | null {
  const s = store();
  if (!s || !pageId) return null;
  try {
    const raw = s.getItem(PREFIX + pageId);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as DraftCache;
    if (!parsed || typeof parsed.key !== 'string' || !parsed.key) return null;
    if (!parsed.tree || typeof parsed.tree !== 'object') return null;
    if (!Array.isArray(parsed.past) || !Array.isArray(parsed.future)) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function clearDraft(pageId: string): void {
  const s = store();
  if (!s || !pageId) return;
  try {
    s.removeItem(PREFIX + pageId);
  } catch {
    // storage unavailable: nothing to clear
  }
}
