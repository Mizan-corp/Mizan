import { SECTOR_OPTIONS } from "@/lib/plans";

/** The activity sign-up opens on: the one a `?sector=` link names when it has a card and is on offer,
 * else retail (or the first card on offer), so a card is always selected. `offered` is the server's
 * list, undefined until it answers. */
export function startingSector(named: string | null, offered: string[] | undefined): string {
  const cards = SECTOR_OPTIONS.map((s) => s.value).filter((v) => !offered?.length || offered.includes(v));
  if (named && cards.includes(named)) return named;
  return cards.includes("retail") ? "retail" : cards[0] ?? "retail";
}
