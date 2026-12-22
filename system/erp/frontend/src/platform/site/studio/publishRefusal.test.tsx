// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { createElement } from 'react';
import PublishStatus, { publishHeaderTitle } from './PublishStatus';
import {syncUILang} from './uiStrings';
// These assertions read the Studio in English; the Studio's own default follows the owner (Arabic here).
syncUILang('en');

const REFUSAL = 'This page cannot be published for the public test host: it references '
  + 'https://wa.me/201067790350. Public pages in synthetic scope only allow addresses on '
  + 'allwirya-rebuild-test-c.allmizan.live or relative links.';

function render(refusal: string, done = false, publishedBefore = true) {
  return renderToStaticMarkup(createElement(PublishStatus, { done, refusal, publishedBefore, busy: false, onClose: () => {} }));
}

describe('a refused publish', () => {
  it('names the refusal in the dialog title instead of the ready or published title', () => {
    expect(publishHeaderTitle(false, '')).not.toBe(publishHeaderTitle(false, REFUSAL));
    expect(publishHeaderTitle(true, '')).not.toBe(publishHeaderTitle(false, REFUSAL));
    expect(render(REFUSAL)).not.toContain(publishHeaderTitle(true, ''));
  });

  it('puts the reason at the top, before anything the author could read as success', () => {
    const html = render(REFUSAL);
    const alertAt = html.indexOf('role="alert"');
    expect(alertAt).toBeGreaterThan(-1);
    // The refusal title and the reason both come before the dialog's body, and the page is
    // never reported as published in the same breath.
    expect(html.slice(0, alertAt)).toContain(publishHeaderTitle(false, REFUSAL));
    expect(html).toContain('https://wa.me/201067790350');
    expect(html).toContain('allwirya-rebuild-test-c.allmizan.live');
  });

  it('says the live page is unchanged, and names the last good publish when there was one', () => {
    const html = render(REFUSAL);
    expect(html).toContain('no new version was saved');
    expect(html).toContain('the last version that published successfully');
    // A first-ever publish has no earlier version to point at.
    expect(render(REFUSAL, false, false)).not.toContain('the last version that published successfully');
  });

  it('shows nothing at all when the publish was not refused', () => {
    const html = render('', true);
    expect(html).not.toContain('role="alert"');
    expect(html).not.toContain('Publishing was refused');
  });
});
