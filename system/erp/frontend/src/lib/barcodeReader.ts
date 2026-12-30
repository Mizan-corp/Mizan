import { type RefObject, useEffect, useRef } from "react";

/** The keys of one code come closer than this; a slow reader or a busy computer may still pause longer. */
export const PAUSE_MS = 1000;
export const FORGET_MS = 10_000;
/** No quantity, price or discount is written this long, and no printed barcode is shorter. */
const BARCODE = 8;

const DIGITS = "٠١٢٣٤٥٦٧٨٩";
/** A code as it was printed, whatever keyboard layout the reader typed it through. */
export const asCode = (text: string): string => text.trim().replace(/[٠-٩]/g, (c) => String(DIGITS.indexOf(c)));

/** The printed barcode a text ends with (UPC, EAN-13 or GTIN-14, whose last digit checks the others), or null.
 * Never a part of a longer number. */
export function barcodeAtEnd(text: string): string | null {
  const digits = /(?:^|\D)(\d{12,14})$/.exec(asCode(text))?.[1];
  return digits && checked(digits) ? digits : null;
}
/** Whether the last digit is the one the others make. */
const checked = (digits: string) => [...digits].reverse().reduce((s, d, i) => s + Number(d) * (i % 2 ? 3 : 1), 0) % 10 === 0;

/** The printed barcode after the digits of an amount: EAN-13 or UPC, or null when all of it may be one code. */
const overAmount = (text: string) => (barcodeAtEnd(text) === text ? null : [text.slice(-13), text.slice(-12)].find((x) => x.length < text.length && barcodeAtEnd(x) === x) ?? null);

const NOT_TEXT = ["button", "checkbox", "file", "radio", "submit"];
const fieldAt = (el: HTMLElement | null) => {
  const field = el?.closest?.<HTMLInputElement>("input, textarea, select, [contenteditable=true]") ?? null;
  return field && !NOT_TEXT.includes(field.type) ? field : null;
};

/** Writes in a field as someone would, so that whoever keeps its value hears of it. */
function write(field: HTMLInputElement, text: string) {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field), "value")?.set?.call(field, text);
  field.dispatchEvent(new Event("input", { bubbles: true }));
}

/** What was scanned. `sure` is false when a long pause fell inside it, or it began before the page was ready:
 * it may be two things typed, or a part, so it counts only if a product has it. `behind`: when nothing has
 * `code`, what was scanned after something that was left in the box; `putBack` writes that there again, once a
 * product has `behind`. */
export type Scan = (code: string, sure: boolean, behind?: string, putBack?: () => void) => void;

/**
 * A barcode reader types a code and ends with Enter. How fast its keys come says nothing: a busy computer
 * spreads them out, and what follows a pause may be another product's code. So a code is everything typed
 * since the last Enter, or 10 seconds of silence.
 *
 * It is heard wherever the focus is, except in a field, which gets what is typed into it and decides for
 * itself. With a scan box (`box`):
 * - the box holds the code, and a key pressed with no field focused goes into it;
 * - in a cart field (`data-cart-number`: a quantity, a discount, a price), what is as long as a barcode is a
 *   scan, and the field goes back to what it was ("typed": to what was typed in it before the scan);
 * - in any other field, a printed barcode at the end of its text is a scan, and is taken out of it. A field for a
 *   long number (a national ID) says what fits it with `pattern`: that is its own, and only what comes after is a scan.
 */
export function useBarcodeReader(onScan: Scan, { box, enabled = true, onLost }: {
  box?: RefObject<HTMLInputElement | null>; enabled?: boolean;
  /** A printed barcode came while it isn't enabled, and no field took it. */
  onLost?: () => void;
} = {}) {
  const hear = useRef(onScan), on = useRef(enabled), lost = useRef(onLost);
  lost.current = onLost;
  hear.current = onScan;
  on.current = enabled;

  useEffect(() => {
    let typed = "", at = 0, sure = true;
    // Where the keys go, and whether some of these went to something else while the page wasn't ready.
    let where: HTMLElement | null = null, elsewhere = false;

    function take(e: KeyboardEvent, ...scan: Parameters<Scan>) {
      e.preventDefault(); // it would press the button the focus is on
      e.stopPropagation();
      hear.current(...scan);
    }

    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      const field = fieldAt(target);
      if (field && !box) return;
      const now = e.timeStamp; // when the key was pressed, not when a busy page got to it
      const place = field ?? box?.current ?? null;
      const paused = now - at > PAUSE_MS, moved = place !== where;
      // Someone who goes to another field begins something else; a reader doesn't stop for that.
      if (now - at > FORGET_MS || (paused && moved)) typed = "";

      if (e.key === "Enter") {
        const code = asCode(typed), certain = sure && !(typed && paused);
        typed = "";
        if (!on.current) { if (!field && /^\d{8,14}$/.test(code) && checked(code)) { e.preventDefault(); e.stopPropagation(); lost.current?.(); } return; }
        if (field) inField(e, field, code, certain);
        else if (code.length >= 3 && (!box || elsewhere)) take(e, code, certain);
        return;
      }
      if (/^(Backspace|Delete|Escape|F\d+)$/.test(e.key)) typed = "";
      if (e.key.length !== 1 || e.ctrlKey || e.metaKey || e.altKey) return;
      if (!field && box && on.current) {
        // A button's key, the cart's own, or a list's.
        if (" +-*/".includes(e.key) || target?.closest?.("[role=menu], [role=listbox]")) return;
        if (!elsewhere) typed = "";
        // The key itself is typed where the focus is by then, over what an older search left there.
        box.current?.focus();
        box.current?.select();
      } else if (!field && !typed && e.key === " ") return;
      if (!typed) { sure = true; elsewhere = false; }
      else if (moved) elsewhere = true;
      if (!on.current) elsewhere = true;
      if (elsewhere || (typed && paused)) sure = false;
      typed += e.key;
      at = now;
      where = place;
    }

    function inField(e: KeyboardEvent, field: HTMLInputElement, code: string, certain: boolean) {
      const text = asCode(field.value ?? "");
      const behind = (shortest: number) =>
        [code, barcodeAtEnd(text)].find((x) => x && x.length >= shortest && x.length < text.length && text.endsWith(x)) ?? undefined;
      if (field === box!.current) {
        if (!text) return;
        const whole = elsewhere && code.endsWith(text) ? code : text;
        // Begun elsewhere, it may be an amount someone typed and then a whole code here.
        take(e, whole, certain, whole !== text ? barcodeAtEnd(text) ?? undefined : behind(3));
      } else if (field.dataset.cartNumber) {
        const amount = field.dataset.cartNumber === "typed", letter = amount ? code.search(/[A-Za-z]/) : -1;
        // A code of the shop's own, from its first letter. The box may have left the letters out.
        const own = letter >= 0 && code.length - letter >= 3 ? code.slice(letter) : null;
        if (!own && (text.length < BARCODE || /^\d+[.,٫]\d{1,2}$/.test(text))) return;
        // Over an amount that was being typed, neither is lost. One in ten numbers ends like an EAN-8, so after that one
        // the amount waits until a product has it.
        const eight = text.slice(-8), printed = own ?? (amount ? overAmount(text) : behind(BARCODE));
        const short = amount && !printed && text.length > 8 && barcodeAtEnd(text) !== text && /^\d{8}$/.test(eight) && checked(eight);
        const end = own && !text.endsWith(own) ? own.replace(/\D/g, "") : printed ?? eight;
        const rest = amount && (printed || short) && text.endsWith(end) ? text.slice(0, text.length - end.length) : "";
        field.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
        if (rest && printed) write(field, rest);
        const whole = own ? code : text, after = short ? eight : printed ?? undefined;
        take(e, whole, certain, after === whole ? undefined : after, ...(short ? [() => { if (field.isConnected && !field.value) write(field, rest); }] : []));
      } else {
        const own = field.pattern && new RegExp(`^(?:${field.pattern})$`).test(text);
        const printed = own ? null : field.pattern ? [text.slice(-13), text.slice(-12)].find((x) => barcodeAtEnd(x) === x) : barcodeAtEnd(text);
        if (!printed) return;
        write(field, field.value.trim().slice(0, -printed.length).trim());
        take(e, printed, true);
      }
    }

    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [box]);
}
