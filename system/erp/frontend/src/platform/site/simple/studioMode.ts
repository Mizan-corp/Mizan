// Which Studio opens (ADR-017 D1): the Simple Studio when the server says it is on for this
// workspace, unless the address or the browser asks for the advanced one. Both edit the same
// pages and settings; this only picks the front door.
export const MODE_KEY = 'mizan.studio.mode';

/** The advanced Studio is forced by `?mode=advanced`, by a page deep link (`?page=<id>`, until
    the on-page editor ships) or by the mode the owner chose last time. `?mode=simple` and
    `?simple=1` (the opt-in address) win: an opted-in workspace opens the Simple Studio there. */
export function advancedForced(search: string, stored: string | null): boolean {
  const q = new URLSearchParams(search);
  if (q.get('mode') === 'simple') return false;
  if (q.get('mode') === 'advanced') return true;
  if (q.get('page')) return true;
  if (q.get('simple') === '1') return false;
  return stored === 'advanced';
}

export function chooseMode(search: string, stored: string | null, enabled: boolean | null): 'simple' | 'advanced' | 'checking' {
  if (advancedForced(search, stored)) return 'advanced';
  if (enabled === null) return 'checking';
  return enabled ? 'simple' : 'advanced';
}

function storage(): Storage | null {
  try { return typeof localStorage === 'undefined' ? null : localStorage; } catch { return null; }
}

export function storedMode(): string | null {
  try { return storage()?.getItem(MODE_KEY) ?? null; } catch { return null; }
}

/** The address to load for a mode, keeping the rest of the query except the page deep link. */
export function modeUrl(href: string, mode: 'simple' | 'advanced'): string {
  const url = new URL(href);
  url.searchParams.set('mode', mode);
  if (mode === 'simple') { url.searchParams.delete('page'); url.searchParams.delete('simple'); }
  return url.pathname + url.search + url.hash;
}

export function switchMode(mode: 'simple' | 'advanced'): void {
  try { storage()?.setItem(MODE_KEY, mode); } catch { /* private mode: the address still decides */ }
  location.assign(modeUrl(location.href, mode));
}
