import { SECTOR_OPTIONS } from "@/lib/plans";

/** The activity sign-up opens on: the one a `?sector=` link names when it has a card and is on offer,
 * else retail (or the first card on offer), so a card is always selected. `offered` is the server's
 * list; "" when none of it has a card. */
export function startingSector(named: string | null, offered: string[]): string {
  const cards = SECTOR_OPTIONS.map((s) => s.value).filter((v) => offered.includes(v));
  if (named && cards.includes(named)) return named;
  return cards.includes("retail") ? "retail" : cards[0] ?? "";
}

/** Shops that sell or repair devices have no card of their own yet: they are retail, with repair tickets added to it. */
const DEVICES = "كمبيوتر كمبيوترات لابتوب موبايل موبايلات تليفونات هواتف اكسسوارات إلكترونيات صيانة تصليح ورشة computers laptops mobiles phones accessories electronics repairs";

/** What people call these shops and the cards don't say, for the search. */
const ALSO: Record<string, string> = {
  retail: "محل دكان بقالة ميني ماركت سوبر ماركت مكتبة supermarket grocery mini market shop store " + DEVICES,
  pharmacy: "صيدلية أدوية drugstore chemist medicines",
  restaurant: "مطعم كافيه قهوة كافتيريا كشري بيتزا مشويات restaurant cafe coffee takeaway",
  plumbing: "محل سباكة حدايد hardware sanitary",
  electrical: "محل كهرباء لمبات كابلات lighting cables",
  tiles: "بورسلين رخام أرضيات porcelain marble flooring",
  paint: "بويات",
};

/** Letters people write either way are the same letter: أ إ آ ا, ة ه, ى ي; marks are dropped. */
const plain = (text: string) =>
  text.toLowerCase().replace(/[\u064B-\u0652\u0640]/g, "").replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي");

const words = (search: string) => plain(search).split(/\s+/).filter(Boolean);

/** Whether the search is for a shop that sells or repairs devices. */
export const asksForDevices = (search: string): boolean =>
  words(search).some((word) => word.length > 2 && plain(DEVICES).split(" ").some((d) => d.startsWith(word)));

/** Whether every word searched for is somewhere in the card's own texts or its other names. */
export function sectorMatches(value: string, texts: (string | undefined)[], search: string): boolean {
  const all = plain([value, ...texts, ALSO[value]].filter(Boolean).join(" "));
  return words(search).every((word) => all.includes(word));
}
