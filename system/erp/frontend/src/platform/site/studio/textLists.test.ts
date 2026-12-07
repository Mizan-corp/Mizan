// @vitest-environment jsdom
// The list variants turn a text block's own lines into real list markup, in both languages,
// so a published page carries ul/li or ol/li and the browser draws the markers.
import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { createElement } from 'react';
import TreePreview, { textListHtml } from './treerender';

function renderText(html: string, variant: string, lang = 'ar', content?: Record<string, { html: string }>) {
  const tree = {
    type: 'section', id: 's1', settings: {},
    children: [{
      type: 'text', id: 't1',
      content: content ?? { [lang]: { html } },
      settings: { desktop: variant ? { variant } : {} },
    }],
  } as never;
  return renderToStaticMarkup(createElement(TreePreview, { tree, lang, device: 'desktop' }));
}

describe('text list variants', () => {
  it('turns the block lines into a real bulleted list', () => {
    const html = renderText('<p>Delivery costs</p><p>No online payment</p>', 'bullet_list');
    expect(html).toContain('mz-text-bullet_list');
    expect(html).toContain('<ul><li>Delivery costs</li><li>No online payment</li></ul>');
  });

  it('uses an ordered list for the numbered variant', () => {
    const html = renderText('<p>First</p><p>Second</p>', 'number_list');
    expect(html).toContain('mz-text-number_list');
    expect(html).toContain('<ol><li>First</li><li>Second</li></ol>');
  });

  it('renders each language from its own slot', () => {
    const content = { ar: { html: '<p>رسوم التوصيل</p>' }, en: { html: '<p>Delivery costs</p>' } };
    expect(renderText('', 'bullet_list', 'ar', content)).toContain('<li>رسوم التوصيل</li>');
    const en = renderText('', 'bullet_list', 'en', content);
    expect(en).toContain('<li>Delivery costs</li>');
    expect(en).not.toContain('رسوم');
  });

  it('leaves a list the author already wrote alone', () => {
    const html = renderText('<ul><li>Kept</li></ul>', 'bullet_list');
    expect(html).toContain('<ul><li>Kept</li></ul>');
    expect(html).not.toContain('<li><ul>');
  });

  it('keeps a plain block as paragraphs', () => {
    const html = renderText('<p>Just a line</p>', '');
    expect(html).toContain('<p>Just a line</p>');
    expect(html).not.toContain('<li>');
  });

  it('builds no empty list from an empty block', () => {
    expect(renderText('', 'bullet_list')).not.toContain('<ul>');
  });

  it('resolves the helper the same way the renderer does', () => {
    expect(textListHtml('<p>a</p><p>b</p>', 'ol')).toBe('<ol><li>a</li><li>b</li></ol>');
    expect(textListHtml('<p>only</p>', 'ul')).toBe('<ul><li>only</li></ul>');
  });
});
