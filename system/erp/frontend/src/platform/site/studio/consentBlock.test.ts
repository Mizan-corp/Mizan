// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { createElement } from 'react';
import TreePreview from './treerender';
import { createPreset } from './nativePresets';
import { assertNativeTree, nativeContentFields, nativeNodes } from './nativeTree';
import { previewPayload, type PageNode } from './pagetree';
import { initialProject } from './model';

const project = structuredClone(initialProject);
const root: PageNode = { id: 'n_root01', type: 'section', settings: { desktop: {} }, content: {} };

function consentTree(): PageNode {
  return { ...root, children: [createPreset(root, 'consent')] };
}

describe('analytics consent block', () => {
  it('inserts one valid consent node carrying copy in both languages', () => {
    const tree = consentTree();
    expect(() => assertNativeTree(tree)).not.toThrow();
    const node = nativeNodes(tree).find(n => n.type === 'consent')!;
    expect(node).toBeTruthy();
    for (const lang of ['ar', 'en']) {
      const c = node.content[lang];
      expect(String(c.title).length).toBeGreaterThan(0);
      expect(String(c.body).length).toBeGreaterThan(0);
      expect(String(c.allow_label).length).toBeGreaterThan(0);
      expect(String(c.deny_label).length).toBeGreaterThan(0);
      expect(String(c.unset_text).length).toBeGreaterThan(0);
    }
    // The three state texts are separate fields, so one notice never has to double as both.
    expect(Object.keys(nativeContentFields('consent')).sort()).toEqual(
      ['allow_label', 'allowed_text', 'body', 'change_label', 'denied_text', 'deny_label', 'title', 'unset_text'],
    );
  });

  it('previews the not-yet-chosen copy with buttons that cannot record anything', () => {
    const html = renderToStaticMarkup(
      createElement(TreePreview, {
        tree: consentTree(), lang: 'ar', device: 'desktop',
        theme: previewPayload(project, 'page-1').theme as never,
      }),
    );
    expect(html).toContain('mz-consent-unset');
    expect(html).toContain('لسه مفيش اختيار متسجل.');
    expect(html).toContain('أوافق على التحليلات');
    expect(html).toContain('disabled');
    expect(html).not.toContain('action="/site/consent"');
  });
});
