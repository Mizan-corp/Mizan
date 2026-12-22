/** The Studio presets' own title and intro for each interactive block, [Arabic, English],
    exactly as nativePresets.ts writes them. The public renderer keeps the same table
    (render.py _PRESET_COPY; tests/test_preset_default_titles.py holds the two equal): a
    line that is still the preset's untouched default is not copy the owner wrote, so the
    public page prints the preset's line in the page's language instead of falling back to
    the other language. Blocks inserted before the presets were bilingual carry only the
    English line. */
export const PRESET_COPY: Record<string, Record<string, readonly [string, string]>> = {
  cart: {title: ['سلة التسوق', 'Shopping cart']},
  checkout: {title: ['إتمام الطلب', 'Checkout']},
  maintenance_track: {title: ['تتبع الصيانة', 'Track your repair']},
  account: {title: ['حسابك', 'Your account']},
  service_request: {title: ['اطلب خدمة', 'Request a service'],
                    intro: ['أخبرنا بما تحتاجه وسنتصل بك.', 'Tell us what you need and we will call you.']},
  services_catalog: {title: ['خدماتنا', 'Our services']},
  account_wishlist: {title: ['محفوظاتي', 'Saved items']},
  account_orders: {title: ['طلباتي', 'Your orders']},
  account_addresses: {title: ['دفتر العناوين', 'Your addresses']},
  form: {title: ['تواصل معنا', 'Contact us']},
};

/** Is this line the block's untouched preset default in `lang`? */
export function isPresetDefault(type: string | undefined, key: string, lang: string, value: unknown): boolean {
  const pair = type ? PRESET_COPY[type]?.[key] : undefined;
  if (!pair || typeof value !== 'string') return false;
  return lang === 'ar' ? value === pair[0] : lang === 'en' ? value === pair[1] : false;
}
