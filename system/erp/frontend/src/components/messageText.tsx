import type { ReactNode } from "react";

// What reads as one thing: a run with a digit in it (a code, a phone number, an amount) and its currency after it.
// A link may break, or it would leave the box.
const WHOLE = /([^\s]*\d[^\s]*(?:[ \u00a0](?:[A-Z]{3}(?![A-Za-z])|\p{L}{1,2}\.\p{L}{1,2}))?)/u;

/** A message's text for the screen, with no code, phone number or price broken over two lines. */
export function messageText(text: string): ReactNode[] {
  return text.split(WHOLE).map((part, i) =>
    i % 2 && !part.includes("://") && part.length <= 28 ? <span key={i} className="whitespace-nowrap">{part}</span> : part);
}
