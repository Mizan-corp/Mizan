// The shop's blocks on the canvas (ADR-020 P2-D7): the server draws them with render.py
// (POST /site/storefront/block-preview) and the canvas shows that markup, inert. There is no
// TypeScript copy of the listing, the product page, the rail, the tiles or the hero, so the
// canvas cannot drift from the published page.
import { useEffect, useState } from 'react';
import type { PageNode } from './pagetree';
import './shop.generated.css';

export const SHOP_PREVIEW_TYPES = ['product_listing', 'product_detail', 'product_rail', 'category_tiles', 'shop_hero'] as const;
export type ShopPreviewFetch = (node: PageNode, language: string, device: string) => Promise<{ html: string; sample: boolean }>;

let fetcher: ShopPreviewFetch | null = null;
const cache = new Map<string, string>();

/** The Studio sets this once, with its signed-in API client. */
export function setShopPreviewFetcher(next: ShopPreviewFetch | null) {
  fetcher = next;
  cache.clear();
}

export function isShopPreviewType(type: unknown): boolean {
  return (SHOP_PREVIEW_TYPES as readonly unknown[]).includes(type);
}

const LOADING: Record<'ar' | 'en', string> = { ar: 'بنرسم البلوك…', en: 'Drawing the block…' };

export function ServerBlock({ node, lang, device }: { node: PageNode; lang: string; device: string }) {
  const key = JSON.stringify([node.id, node.type, node.settings, node.content, lang, device]);
  const [html, setHtml] = useState<string | null>(() => cache.get(key) ?? null);
  useEffect(() => {
    const hit = cache.get(key);
    if (hit !== undefined) { setHtml(hit); return; }
    const get = fetcher;
    if (!get) return;
    let live = true;
    const timer = setTimeout(() => {
      get(node, lang, device).then(result => {
        cache.set(key, result.html);
        if (live) setHtml(result.html);
      }).catch(() => { if (live) setHtml(''); });
    }, 200);
    return () => { live = false; clearTimeout(timer); };
    // node is captured through key
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  if (html === null) {
    return <div className="mz-shop-loading" aria-busy="true">{LOADING[lang.split('-')[0] === 'ar' ? 'ar' : 'en']}</div>;
  }
  return <div className="mz-shop-server" inert dangerouslySetInnerHTML={{ __html: html }} />;
}
