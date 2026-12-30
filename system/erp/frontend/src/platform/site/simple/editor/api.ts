// The editor's calls: the section types, the site's pages, a page's draft and the address of its preview.
import { SiteApiError, siteRequestHeaders, type PageSummary } from '../../studio/sitePages';
import type { Lang, Registry, SiteDocument, Words } from './document';
import type { Problem } from './problems';

/** `place`: `page`, or the platform's own page this address makes it (`shop`, `cart`, …). `hidden`: visitors can't open it. */
export type EditorPage = PageSummary & { kind?: string; template?: string | null; place?: string; hidden?: boolean };
export type PageDetail = EditorPage & { draft_tree: unknown; published_tree: unknown; edit_token: string };
/** A page's preview is at `<base>/<its id>?lang=ar`, for this many minutes. */
export type Preview = { base: string; minutes: number };
/** What «انشر» would do now: nothing is written. */
/** `first_shown`: the pages visitors could open for the first time after this publish. */
export type PublishCheck = { documents: { id: string }[]; first_shown: { id: string; slug: string; empty?: boolean }[]; problems: Problem[]; search_engines: boolean; left_out?: LeftOut[] };
/** Records a section could show and the owner hasn’t put on the site, in their module’s own words. `live`: a published section draws them. */
export type LeftOut = { source: string; line: Words; detail: Words; agree: string | null; can: boolean; live: boolean };
export type SiteRecord = { id: string; name: string; image: string | null };
/** Records by name, or the named ones. `offered`: false while their module is off or keeps them off the site. */
export type FindRecords = (source: string, what: { q?: string; ids?: string[] }) => Promise<{ offered: boolean; items: SiteRecord[] }>;
/** An older version of a document: one that was published, or its draft until that moment. `live`: what visitors get now. */
export type Version = { id: string; kind: 'published' | 'draft'; at: string; by: string | null; live: boolean };
export type Published = { result: 'published' | 'nothing_to_publish'; documents: { id: string }[]; can_wait?: Problem[] };

/** A refusal that names the fields it is about. */
export class EditorError extends SiteApiError {
  constructor(status: number, detail: string, public problems: Problem[]) { super(status, detail); }
}
type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export function createEditorClient(baseUrl: string, fetchImpl: FetchLike = (input, init) => fetch(input, init)) {
  async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const response = await fetchImpl(`${baseUrl}${path}`, {
      method, credentials: 'include', cache: 'no-store',
      headers: siteRequestHeaders(baseUrl, method, body !== undefined, typeof document === 'undefined' ? '' : document.cookie),
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = (data as { detail?: unknown } | null)?.detail;
      const named = detail && typeof detail === 'object' ? (detail as { message?: string; problems?: Problem[] }) : null;
      throw new EditorError(response.status, typeof detail === 'string' ? detail : named?.message ?? '', named?.problems ?? []);
    }
    return data as T;
  }
  return {
    registry: () => call<Registry>('GET', '/site/sections'),
    pages: (kind: 'page' | 'group' = 'page') => call<{ items: EditorPage[] }>('GET', `/site/pages?kind=${kind}`).then((r) => r.items),
    create: (page: { slug?: string; titles: Words; tree: SiteDocument; kind?: 'group'; template?: string }) => call<PageDetail>('POST', '/site/pages', page),
    rename: (id: string, titles: Words) => call<PageDetail>('PUT', `/site/pages/${id}/titles`, { titles }),
    address: (id: string, slug: string) => call<{ slug: string }>('PUT', `/site/pages/${id}/address`, { slug }),
    hide: (id: string, hidden: boolean) => call<{ hidden: boolean }>('PUT', `/site/pages/${id}/hidden`, { hidden }),
    makeHome: (id: string) => call<PageDetail>('POST', `/site/pages/${id}/home`),
    remove: (id: string) => call<EditorPage>('POST', `/site/pages/${id}/archive`),
    bringBack: (id: string) => call<EditorPage>('POST', `/site/pages/${id}/reopen`),
    site: async () => {
      const [first] = (await call<{ items: PageSummary[] }>('GET', '/site/pages?kind=site')).items;
      return first ? call<PageDetail>('GET', `/site/pages/${first.id}`) : null;
    },
    page: (id: string) => call<PageDetail>('GET', `/site/pages/${id}`),
    save: (id: string, tree: unknown, token: string) => call<PageDetail>('PUT', `/site/pages/${id}/draft`, { tree, expected_token: token }),
    records: (lang: Lang): FindRecords => (source, { q = '', ids = [] }) =>
      call('GET', `/site/records?${new URLSearchParams({ source, lang, ...(q ? { q } : {}), ...(ids.length ? { ids: ids.join(',') } : {}) })}`),
    versions: (id: string) => call<{ items: Version[] }>('GET', `/site/pages/${id}/history`).then((r) => r.items),
    version: (id: string, version: string) => call<{ tree: unknown }>('GET', `/site/pages/${id}/history/${version}`).then((r) => r.tree),
    keepVersion: (id: string) => call<null>('POST', `/site/pages/${id}/history`),
    discard: () => call<{ documents: string[] }>('POST', '/site/drafts/discard'),
    check: () => call<PublishCheck>('GET', '/site/publish'),
    publish: (firstShown: string[]) => call<Published>('POST', '/site/publish', { first_shown: firstShown }),
    showLeftOut: ({ source, agree }: LeftOut) => call<{ shown: number }>('POST', '/site/records/show', { source, ...(agree ? { agree } : {}) }),
    preview: () => call<Preview>('POST', '/site/preview'),
  };
}
export type EditorClient = ReturnType<typeof createEditorClient>;
