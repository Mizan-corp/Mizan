// @vitest-environment jsdom
import {afterEach, describe, expect, it, vi} from 'vitest';
import {createElement as h} from 'react';
import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import NativeCardControls from './NativeCardControls';
import type {PageNode} from './pagetree';

function column(): PageNode {
  return {
    id: 'col1',
    type: 'columns',
    content: {en: {}, ar: {}},
    children: [
      {id: 'h2', type: 'heading', content: {en: {text: 'Name'}, ar: {text: 'اسم'}}},
      {id: 't2', type: 'text', content: {en: {text: 'Price'}, ar: {text: 'سعر'}}},
      {id: 'i1', type: 'image', content: {en: {alt: 'Photo'}, ar: {alt: 'صورة'}}},
    ],
    card: {
      module: 'inventory',
      source: 'website_cards',
      content: {
        en: {limit: 3, targets: {name: 'h2', price: 't2', image: 'i1'}},
        ar: {limit: 3, targets: {name: 'h2', price: 't2', image: 'i1'}},
      },
    },
  } as unknown as PageNode;
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

describe('product-card source list auth', () => {
  it('sends the hosted session bearer on both module-settings reads', async () => {
    vi.stubEnv('VITE_STUDIO_API', 'https://studio.example/api');
    vi.stubGlobal('localStorage', {getItem: (key: string) => (key === 'mizan.session' ? JSON.stringify({token: 'tok-cards'}) : null)});
    const seen: Array<{url: string; auth: string}> = [];
    vi.stubGlobal('fetch', async (input: string, init?: RequestInit) => {
      const headers = (init?.headers ?? {}) as Record<string, string>;
      seen.push({url: String(input), auth: headers['Authorization'] ?? ''});
      const body = String(input).endsWith('/cards')
        ? {value: {products: ['p1']}}
        : {products: {items: [{id: 'p1', name: 'Laptop'}]}};
      return {ok: true, json: async () => body} as unknown as Response;
    });
    render(h(NativeCardControls, {
      node: column(), language: 'en' as const, apiBase: 'https://studio.example/api',
      soloRow: true, onSoloRow: () => {}, onChange: () => {},
    }));
    // Every button here only sets local state or calls a mock; clicking them all
    // reaches the source-list load without depending on panel copy or order.
    for (const button of screen.getAllByRole('button')) fireEvent.click(button);
    await screen.findByText('Laptop');
    expect(seen.map(s => s.auth)).toEqual(['Bearer tok-cards', 'Bearer tok-cards']);
    expect(seen.map(s => s.url).sort()).toEqual([
      'https://studio.example/api/site/module-settings/inventory/cards',
      'https://studio.example/api/site/module-settings/inventory/choices',
    ]);
  });
});
