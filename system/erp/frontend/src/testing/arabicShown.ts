// What a screen in English mode still writes in Arabic (E1-06b): its text and the names it gives
// controls (aria-label, title, placeholder, alt). Arabic-Indic digits count too. The owner's own
// Arabic data may show only where the screen marks it lang="ar" (a zone's Arabic name beside its
// English one), so nothing the screen writes itself can pass as data.
const ARABIC = /[\u0600-\u06FF]/;
const NAMES = ["aria-label", "title", "placeholder", "alt", "aria-description"];

/** Marked by the screen itself. The page's own <html lang="ar">, which `@/i18n` sets when it loads,
 * says nothing about a text on an English screen: counting it would pass everything. */
function marked(el: Element | null): boolean {
  const by = el?.closest('[lang="ar"]');
  return !!by && by !== document.documentElement;
}

/** `data`: the owner's names with no English (a product's Arabic name) that a control's English name
 * may hold, such as "Select بن محوج"; an attribute can't mark a part of itself as Arabic. */
export function arabicShown(root: Element = document.body, data: string[] = []): string[] {
  const out = new Set<string>();
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const text = node.textContent ?? "";
    const parent = node.parentElement;
    if (!ARABIC.test(text) || !parent || parent.closest("script,style") || marked(parent)) continue;
    out.add(text.trim());
  }
  for (const el of Array.from(root.querySelectorAll("*")).concat(root)) {
    if (marked(el)) continue;
    for (const name of NAMES) {
      const value = el.getAttribute(name);
      if (value && ARABIC.test(data.reduce((rest, d) => rest.split(d).join(""), value))) out.add(`[${name}] ${value}`);
    }
  }
  return [...out];
}
