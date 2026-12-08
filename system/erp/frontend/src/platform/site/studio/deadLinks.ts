// Publish-time dead-link count for the site editor.
//
// A link the author placed can point at a path with no page behind it. The
// renderer prints it anyway, so the visitor gets a 404 and nobody notices until
// a customer does. The publish dialog reports how many links have nothing
// behind them, as a notice: it never blocks publishing, and it never lists them.
//
// Rules (main, 2026-12-08 15:13):
// - a target has a page if ANY page exists at that path, draft or published, so
//   links to pages still being built are not nagged about; an archived page does
//   not serve and does not count;
// - a link to the root only warns when no page is marked home, which is the one
//   case where it really 404s;
// - off-site targets, anchors, mailto and tel are not this site's pages.
type ContentNode = {
  content?: Record<string, Record<string, unknown> | undefined>;
  children?: ContentNode[];
};

type ChromeLinks = {
  header?: { links?: unknown; actions?: unknown; bar_links?: unknown };
  footer?: { links?: unknown; groups?: unknown };
};

export type PagePath = { slug: string; status?: string; is_home?: boolean };

function hrefsOf(value: unknown, out: string[]): void {
  if (!Array.isArray(value)) return;
  for (const item of value) {
    if (!item || typeof item !== 'object') continue;
    const href = (item as { href?: unknown }).href;
    if (typeof href === 'string') out.push(href);
  }
}

export function internalTargets(tree: ContentNode | null | undefined, chrome: ChromeLinks | null | undefined): string[] {
  const out: string[] = [];
  const walk = (node: ContentNode | null | undefined) => {
    if (!node || typeof node !== 'object') return;
    // One element with a link is one link, however many languages carry it.
    const here = new Set<string>();
    for (const fields of Object.values(node.content ?? {})) {
      if (!fields || typeof fields !== 'object') continue;
      const href = (fields as { href?: unknown }).href;
      if (typeof href === 'string') here.add(href);
    }
    out.push(...here);
    for (const child of node.children ?? []) walk(child);
  };
  walk(tree);
  const header = chrome?.header;
  if (header) {
    hrefsOf(header.links, out);
    hrefsOf(header.actions, out);
    hrefsOf(header.bar_links, out);
  }
  const footer = chrome?.footer;
  if (footer) {
    hrefsOf(footer.links, out);
    const groups = footer.groups;
    if (Array.isArray(groups)) for (const group of groups) {
      if (group && typeof group === 'object') hrefsOf((group as { links?: unknown }).links, out);
    }
  }
  return out.filter(href => href.startsWith('/') && !href.startsWith('//'));
}

function pathOf(href: string): string {
  const cut = href.split('#')[0].split('?')[0];
  if (cut.length > 1 && cut.endsWith('/')) return cut.replace(/\/+$/, '');
  return cut || '/';
}

export function deadLinkCount(tree: ContentNode | null | undefined, chrome: ChromeLinks | null | undefined, pages: PagePath[]): number {
  const live = new Set<string>();
  let home = false;
  for (const page of pages ?? []) {
    if (!page || typeof page.slug !== 'string') continue;
    if (page.status === 'archived') continue;
    live.add(pathOf('/' + page.slug));
    if (page.is_home === true) home = true;
  }
  let dead = 0;
  for (const href of internalTargets(tree, chrome)) {
    const path = pathOf(href);
    if (path === '/') {
      if (!home) dead += 1;
      continue;
    }
    if (!live.has(path)) dead += 1;
  }
  return dead;
}
