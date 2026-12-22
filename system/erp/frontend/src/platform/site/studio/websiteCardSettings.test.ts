import { describe, expect, it } from 'vitest';
import { validCardPolicy } from './WebsiteCardSettings';

// The payload the server actually returns for schema v4, which is what broke the
// panel: show_availability is a fourth toggle the old validator had never seen.
const v4 = {
  products: ['11111111-1111-1111-1111-111111111111', '22222222-2222-2222-2222-222222222222'],
  show_price: true,
  show_image: true,
  show_description: true,
  show_availability: true,
  currency: 'EGP',
  schema: 'mizan.inventory-website-cards.experimental.v4',
};

describe('card policy verification', () => {
  it('accepts the v4 payload the server returns, show_availability included', () => {
    expect(validCardPolicy(v4)).toBe(true);
  });

  it('ignores a field the panel does not use, so a schema addition cannot disable the panel again', () => {
    expect(validCardPolicy({ ...v4, show_something_new: true })).toBe(true);
  });

  it('still rejects a payload the panel cannot use', () => {
    expect(validCardPolicy(null)).toBe(false);
    expect(validCardPolicy({ ...v4, products: 'not-an-array' })).toBe(false);
    expect(validCardPolicy({ ...v4, show_availability: 'yes' })).toBe(false);
    expect(validCardPolicy({ ...v4, currency: null })).toBe(false);
    expect(validCardPolicy({ ...v4, currency: 'XYZ' })).toBe(false);
  });
});
