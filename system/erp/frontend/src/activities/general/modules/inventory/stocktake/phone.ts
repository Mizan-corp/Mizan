// Which phone this is: an id the browser makes once and keeps, so a stocktake knows the same person on two
// phones from one, and the owner sees the phone whose counts haven't arrived.
import { newLocalId } from "@app/lib/offline";

export type PhoneKind = "iphone" | "ipad" | "android" | "android_tablet" | "computer" | "unknown";
const KEY = "mizan.stocktake.phone";
/** The server's id for a page from before phones had one. */
export const UNNAMED = "00000000-0000-0000-0000-000000000000";
let id: string | null = null;

export function phoneId(): string {
  if (id) return id;
  try { id = localStorage.getItem(KEY); } catch { /* a browser that keeps nothing: an id for as long as the page lives */ }
  if (!id) {
    id = newLocalId();
    try { localStorage.setItem(KEY, id); } catch { /* as above */ }
  }
  return id;
}

export function phoneKind(agent = navigator.userAgent, touches = navigator.maxTouchPoints): PhoneKind {
  if (/iPhone/.test(agent)) return "iphone";
  if (/iPad/.test(agent) || (/Macintosh/.test(agent) && touches > 1)) return "ipad"; // an iPad says it is a Mac
  if (/Android/.test(agent)) return /Mobile/.test(agent) ? "android" : "android_tablet";
  return /Windows|Macintosh|Linux|CrOS/.test(agent) ? "computer" : "unknown";
}
