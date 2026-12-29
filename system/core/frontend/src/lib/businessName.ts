/**
 * The business name a surface should show, in the language that surface is in.
 *
 * A workspace can hold its name in both languages: company_name_ar and
 * company_name_en. company_name is the older single field and stays the
 * fallback, so a workspace that has only ever set one name reads exactly as it
 * did before. When the language's own name is empty, the other language's name
 * is used rather than falling through to the tenant record: a business that has
 * written "ويريا" in Arabic should still read "ويريا" on its English page, not
 * "Sign In to …" with the name missing or a long tenant record name instead.
 */
export interface BusinessNames {
  company_name?: string;
  company_name_ar?: string;
  company_name_en?: string;
}

export function businessName(
  names: BusinessNames | null | undefined,
  fallback: string | null | undefined,
  isArabic: boolean,
): string {
  const ar = (names?.company_name_ar ?? "").trim();
  const en = (names?.company_name_en ?? "").trim();
  const single = (names?.company_name ?? "").trim();
  // Sign-up asks for one name: when it is in Arabic, an Arabic page shows it rather than the English one added later.
  const written = [single, (fallback ?? "").trim()].find((name) => /[\u0600-\u06FF]/.test(name));
  const order = isArabic ? [ar, written, en, single] : [en, ar, single];
  return order.find(Boolean) ?? (fallback ?? "").trim();
}
