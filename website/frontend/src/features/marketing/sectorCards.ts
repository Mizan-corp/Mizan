import { SECTOR_OPTIONS } from "@/lib/plans";

/** The activity sign-up opens on: the one a `?sector=` link names when it has a card and is on offer,
 * else retail (or the first card on offer), so a card is always selected. `offered` is the server's
 * list; "" when none of it has a card. */
export function startingSector(named: string | null, offered: string[]): string {
  const cards = SECTOR_OPTIONS.map((s) => s.value).filter((v) => offered.includes(v));
  if (named && cards.includes(named)) return named;
  return cards.includes("retail") ? "retail" : cards[0] ?? "";
}

/** What people call these shops and the cards don't say, for the search. */
const ALSO: Record<string, string> = {
  retail: "محل دكان بقالة ميني ماركت سوبر ماركت مكتبة supermarket grocery mini market shop store",
  pharmacy: "صيدلية أدوية drugstore chemist medicines",
  plumbing: "محل سباكة حدايد hardware sanitary",
  electrical: "محل كهرباء لمبات كابلات lighting cables",
  tiles: "بورسلين رخام أرضيات porcelain marble flooring",
  paint: "بويات",
};

/** Letters people write either way are the same letter: أ إ آ ا, ة ه, ى ي; marks are dropped. */
const plain = (text: string) =>
  text.toLowerCase().replace(/[\u064B-\u0652\u0640]/g, "").replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي");

/** Whether every word searched for is somewhere in the card's own texts or its other names. */
export function sectorMatches(value: string, texts: (string | undefined)[], search: string): boolean {
  const all = plain([value, ...texts, ALSO[value]].filter(Boolean).join(" "));
  return plain(search).split(/\s+/).every((word) => all.includes(word));
}
