// Guides: the screens' logic that isn't drawing (tested in __tests__/lib.test.ts).
import { apiUrl } from "@/lib/api";
import { date, dayHeading, dayMonth } from "@/lib/format";
import type { Guide, GuideIn, GuideRecord } from "./api";

export type Side = "ar" | "en";
export type Need = "title" | "body" | "record";
/** The form: what is saved, with the whole record beside its reference. */
export type Form = Omit<GuideIn, "record" | "version" | "published"> & { record: GuideRecord | null };

export const EMPTY: Form = { title: "", title_en: "", body: "", body_en: "", photo_url: null, record: null };

export const formOf = (g: Guide): Form =>
  ({ title: g.title, title_en: g.title_en, body: g.body, body_en: g.body_en, photo_url: g.photo_url, record: g.record });

/** The words in a text, without its marks. */
export const bare = (html: string): string => html.replace(/<[^>]*>/g, " ").replace(/&nbsp;/g, " ").trim();

export const titleOf = (g: { title: string; title_en: string }, side: Side): string => (side === "en" ? g.title_en : g.title);
export const bodyOf = (g: { body: string; body_en: string }, side: Side): string => (side === "en" ? g.body_en : g.body);

/** What is still missing before the guide can be on the website (the server checks the same). */
export function missing(form: Form, main: Side, mustLead: boolean): Need[] {
  const out: Need[] = [];
  if (!titleOf(form, main).trim()) out.push("title");
  if (!bare(bodyOf(form, main))) out.push("body");
  if (mustLead && !form.record) out.push("record");
  return out;
}

const key = (f: Form) => JSON.stringify([f.title, f.title_en, f.body, f.body_en, f.photo_url, f.record && [f.record.source, f.record.id]]);
export const same = (a: Form, b: Form): boolean => key(a) === key(b);

/** «العنوان، والكلام، والخدمة أو المنتج» · "a title, the text and a service or product" */
export function listed(names: string[], en: boolean): string {
  if (names.length < 2) return names.join("");
  return en ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names.map((x, i) => (i ? `و${x}` : x)).join("، ");
}

/** «النهارده», «امبارح», «20 ديسمبر», with the year when it isn't this one. */
export function when(iso: string, now: Date = new Date()): string {
  const day = dayHeading(iso, now);
  if (!/[،,]/.test(day)) return day;
  return new Date(iso).getFullYear() === now.getFullYear() ? dayMonth(iso) : date(iso);
}

/** Which way a name reads: «SSD ولا هارد عادي؟» is Arabic, though it begins with a Latin word. */
export const dirOf = (text: string): "rtl" | "ltr" => (/[\u0600-\u06ff]/.test(text) ? "rtl" : "ltr");

export const photoSrc = (url: string | null | undefined): string | null => (!url ? null : /^https?:\/\//.test(url) ? url : apiUrl(url));

const PHOTO_TYPES = ["image/jpeg", "image/png", "image/webp"];
export const PHOTO_ACCEPT = PHOTO_TYPES.join(",");
/** Why this file can't be a guide's photo; null when it can. */
export function photoProblem(file: File): string | null {
  if (!PHOTO_TYPES.includes(file.type)) return "الصورة لازم تكون JPG أو PNG أو WebP";
  return file.size > 5 * 1024 * 1024 ? "الصورة أكبر من 5 ميجا" : null;
}

/** A link as typed, ready to be one: "example.com" gets its https. Null when it can't be a link. */
export function linkOf(typed: string): string | null {
  const text = typed.trim();
  if (/^(https?:\/\/|mailto:|tel:)\S+$/i.test(text)) return text;
  return /^[^\s/:]+\.[^\s:]{2,}$/.test(text) ? `https://${text}` : null;
}
