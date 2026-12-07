// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest';
import { clearDraft, readDraft, writeDraft } from './nativeDraftCache';

const page = 'page-1';
const draft = { key: 'abc123', tree: { type: 'section', id: 's1', children: [{ type: 'text', id: 't1' }] }, past: [{ type: 'section', id: 's1', children: [] }], future: [], at: 0 };

describe('the unsaved-work cache', () => {
  beforeEach(() => window.sessionStorage.clear());

  it('keeps a draft so a reload can restore it', () => {
    expect(writeDraft(page, draft)).toBe(true);
    const back = readDraft(page);
    expect(back?.key).toBe('abc123');
    expect((back?.tree as { children: unknown[] }).children).toHaveLength(1);
    expect(back?.past).toHaveLength(1);
  });

  it('keeps the undo stack, so undo still works after a reload', () => {
    writeDraft(page, draft);
    expect(readDraft(page)?.past).toHaveLength(1);
  });

  it('never mixes two pages up', () => {
    writeDraft(page, draft);
    expect(readDraft('page-2')).toBeNull();
  });

  it('drops the draft once the page is saved', () => {
    writeDraft(page, draft);
    clearDraft(page);
    expect(readDraft(page)).toBeNull();
  });

  it('refuses a corrupt entry instead of restoring garbage', () => {
    window.sessionStorage.setItem('mizan.studio.draft.' + page, '{not json');
    expect(readDraft(page)).toBeNull();
    window.sessionStorage.setItem('mizan.studio.draft.' + page, JSON.stringify({ key: 'x' }));
    expect(readDraft(page)).toBeNull();
  });

  it('refuses a draft too large to be a page body', () => {
    const huge = { ...draft, tree: { type: 'section', id: 's1', text: 'x'.repeat(2_100_000) } };
    expect(writeDraft(page, huge)).toBe(false);
    expect(readDraft(page)).toBeNull();
  });

  it('survives an edit that only changes settings', () => {
    writeDraft(page, { ...draft, key: 'def456', tree: { type: 'section', id: 's1', settings: { desktop: { background_image: '/uploads/a.png' } }, children: [] } });
    const back = readDraft(page);
    expect(back?.key).toBe('def456');
    expect(JSON.stringify(back?.tree)).toContain('background_image');
  });
});
