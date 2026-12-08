import { describe, expect, it } from 'vitest';
import { missingCopyCounts, pickContentLanguage } from './contentLang';

describe('pickContentLanguage', () => {
  it('defaults to English on first load of a bilingual page', () => {
    expect(pickContentLanguage(['en', 'ar'], 'en', true)).toBe('en');
  });
  it('falls back to Arabic on first load of an Arabic-titled page', () => {
    expect(pickContentLanguage(['ar'], 'en', true)).toBe('ar');
  });
  it('keeps the selected language on in-app switches', () => {
    expect(pickContentLanguage(['en', 'ar'], 'ar', false)).toBe('ar');
    expect(pickContentLanguage(['en', 'ar'], 'en', false)).toBe('en');
  });
  it('keeps Arabic on a page whose title exists only in English', () => {
    // Titles are not content: an English-only title still holds Arabic content.
    expect(pickContentLanguage(['en'], 'ar', false)).toBe('ar');
  });
});

describe('missingCopyCounts', () => {
  const tree = {
    content: { ar: { title: 'العنوان' }, en: { title: 'Title' } },
    children: [
      { content: { ar: { label: 'عربي بس' } } },
      { content: { en: { label: 'English only' } } },
      { content: {} },
      { content: { ar: { title: ' ' }, en: { title: 'Blank Arabic is a gap' } } },
    ],
  };

  it('counts a node per language it has no copy in, and skips empty placeholders', () => {
    expect(missingCopyCounts(tree)).toEqual({ ar: 2, en: 1 });
  });

  it('treats whitespace as no copy', () => {
    expect(missingCopyCounts({ content: { ar: { title: '   ' }, en: { title: 'Set' } } })).toEqual({ ar: 1, en: 0 });
  });

  it('returns zeros for a missing tree', () => {
    expect(missingCopyCounts(null)).toEqual({ ar: 0, en: 0 });
  });
});
