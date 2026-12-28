/** Mizan's phone and WhatsApp number, for the website and the owner panel: change it here only. */
export const PHONE_DIGITS = "201067790350"; // E.164 without "+", for wa.me and tel: links

export function whatsappHref(text?: string): string {
  return `https://wa.me/${PHONE_DIGITS}${text ? `?text=${encodeURIComponent(text)}` : ""}`;
}
