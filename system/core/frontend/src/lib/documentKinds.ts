import data from "../../../backend/app/catalog/document_kinds.json";

/** Every kind of document the archive shows, by name. The printed page and the server's messages read the same file
 * (platform/archive/kinds.py). */
export const DOCUMENT_KINDS: Record<string, { ar: string; en: string } | undefined> = data;
