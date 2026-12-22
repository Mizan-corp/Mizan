// A field that refuses text has to say so, and its limit has to fit real prose.
import { describe, expect, it } from 'vitest';
import { fieldLimitNotice, nativeContentFields } from './nativeTree';

describe('content field limits', () => {
  it('leaves room for a real paragraph in a text block', () => {
    expect(nativeContentFields('text').html).toBeGreaterThanOrEqual(40000);
  });

  it('leaves room for a subtitle or eyebrow in a heading', () => {
    expect(nativeContentFields('heading').text).toBeGreaterThanOrEqual(600);
  });

  it('does not shrink a long image description to a tweet', () => {
    expect(nativeContentFields('image').alt).toBeGreaterThanOrEqual(500);
  });

  it('says nothing while the value is short', () => {
    expect(fieldLimitNotice(10, 600, false)).toBeNull();
  });

  it('shows the count as the limit approaches', () => {
    expect(fieldLimitNotice(500, 600, false)).toBe('500/600');
  });

  it('names the limit and where long copy belongs once it is reached', () => {
    expect(fieldLimitNotice(600, 600, false)).toContain('Limit reached: 600 characters');
    expect(fieldLimitNotice(600, 600, false)).toContain('text block');
    expect(fieldLimitNotice(600, 600, true)).toContain('الحد الأقصى 600');
  });

  it('stays quiet for a field with no limit', () => {
    expect(fieldLimitNotice(9999, 0, false)).toBeNull();
  });
});
