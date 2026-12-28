/**
 * Who sells Mizan, and how to reach them. Used by the legal pages, the contact
 * page and the footer: change it here only. A legal form, a registration or a VAT statement is the
 * owner's to give: don't add one here or on a page.
 */
import { PHONE_DIGITS } from "@/lib/contact";

export { whatsappHref } from "@/lib/contact";

export const BUSINESS = {
  product: { ar: "ميزان", en: "Mizan" },
  seller: { ar: "عمار محمد السيد محمد", en: "Ammar Mohamed Elsayed Mohamed" },
  city: { ar: "السويس، مصر", en: "Suez, Egypt" },
  phoneDigits: PHONE_DIGITS,
  phoneDisplay: "+20 106 779 0350",
  /** When the current version of each legal page took effect. */
  effective: {
    terms: { ar: "28 ديسمبر 2026", en: "28 December 2026" },
    privacy: { ar: "23 نوفمبر 2026", en: "23 November 2026" },
    "refund-policy": { ar: "28 ديسمبر 2026", en: "28 December 2026" },
  },
} as const;

export const PHONE_HREF = `tel:+${BUSINESS.phoneDigits}`;
