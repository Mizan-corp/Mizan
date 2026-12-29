// The sign-in page's three looks; the shop's owner picks one in Settings (`login_look`).
export const LOOKS = ["people", "big_name", "card"] as const;
export type Look = (typeof LOOKS)[number];
export const lookOf = (value: unknown): Look => LOOKS.find((l) => l === value) ?? "people";

export const HOUSE = "#651E2C";
const INK = "#17181C";

function light(colour: string): number {
  const part = (i: number) => {
    const v = parseInt(colour.slice(i, i + 2), 16) / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * part(1) + 0.7152 * part(3) + 0.0722 * part(5);
}

/** How far apart two colours are, 1 to 21 (WCAG). */
export function contrast(a: string, b: string): number {
  const [x, y] = [light(a), light(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

const isColour = (c: unknown): c is string => typeof c === "string" && /^#[0-9a-f]{6}$/i.test(c);

export interface Colours {
  /** The button, and the writing that reads on it. */
  button: string;
  onButton: string;
  /** Links on white. */
  link: string;
  /** Behind the card. */
  behind: string;
}

/** A colour too light to stand apart from the white card. */
export const tooLight = (colour: string | undefined) => isColour(colour) && contrast(colour, "#FFFFFF") < 3;

/** The first real colour of those given (the shop's own, then its theme's), else Mizan's burgundy. */
export function coloursOf(...chosen: unknown[]): Colours {
  const own = chosen.find(isColour) ?? HOUSE;
  const onWhite = contrast(own, "#FFFFFF");
  return {
    button: own,
    onButton: onWhite >= contrast(own, INK) ? "#FFFFFF" : INK,
    link: onWhite >= 4.5 ? own : INK,
    behind: onWhite >= 3 ? own : HOUSE,
  };
}
