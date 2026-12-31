/** Search in the settings, by the words people use for them (`words` in each settings.json), in Arabic and
 * English at once, whatever the screen's language. No server: everything it looks in is already here. */
import type { Setting, SettingsAnswer, SettingsPageInfo, SettingsSection } from "./types";

/** Where a page is: here, or for now the screen it stands for. */
export const addressOf = (page: SettingsPageInfo) => page.to ?? `/settings/${page.id}`;

/** Where a section's settings are: on its page, or on the list of the things it asks about. */
export const placeOf = (page: SettingsPageInfo, section: SettingsSection) => [`/settings/${page.id}`, section.each && page.each?.[section.each]].filter(Boolean).join("/");

/** Something that can be found: a setting, a page, or a panel its owner draws itself. */
export interface Entry {
  id: string;
  page: SettingsPageInfo;
  title: string;
  title_en: string;
  /** Where it is, when that isn't its page's own address. */
  at?: string;
  /** The setting, when it is one: its value is shown beside it. */
  setting?: Setting;
  /** Each field's words, and how much finding it there counts. */
  fields: [string[], number][];
}

/** Where what was found opens: its page, at the setting or the panel itself. */
export const openAt = ({ id, page, at }: Entry) => (id === page.id ? addressOf(page) : `${at ?? `/settings/${page.id}`}?at=${encodeURIComponent(id)}`);

/** One spelling for the ways a word is written: أ/ا, ة/ه, ى/ي, marks, Arabic digits. */
const spelling = (text: string) => text.toLowerCase().normalize("NFKD")
  .replace(/[\u064B-\u065F\u0670\u0640\u0300-\u036f]/g, "")
  .replace(/[أإآٱ]/g, "ا").replace(/ى|ئ/g, "ي").replace(/ة/g, "ه").replace(/ؤ/g, "و")
  .replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d)))
  .replace(/[^\p{L}\p{N}]+/gu, " ").trim();

/** A word with and without its article, so that «الطابعة» and «طابعة» are one, and so is «الطا» on the way there. */
const forms = (word: string) => (word.length > 3 && word.startsWith("ال") ? [word, word.slice(2)] : [word]);
const split = (text: string) => spelling(text).split(" ").filter(Boolean);
const bare = (words: string[]) => words.map((word) => forms(word).at(-1)).join(" ");
const wordsOf = (...texts: (string | undefined)[]) => split(texts.filter(Boolean).join(" ")).flatMap(forms);

/** Everything that can be found, in the order of the settings' list: of two that count the same, the one higher there comes first. */
export function entriesOf({ groups, ...answer }: SettingsAnswer): Entry[] {
  const group = (p?: SettingsPageInfo) => { const at = groups.findIndex((g) => g.id === p?.group); return at < 0 ? groups.length : at; };
  const pages = [...answer.pages].sort((a, b) => group(a) - group(b)), place = new Map(pages.map((p, i) => [p.id, i]));
  const sections = [...answer.sections].sort((a, b) => (place.get(a.page) ?? 0) - (place.get(b.page) ?? 0));
  const pageOf = new Map(pages.map((p) => [p.id, p]));
  const within = (p: SettingsPageInfo): [string[], number] => [wordsOf(p.title, p.title_en), 1.2];
  const out: Entry[] = pages.map((p) => (
    // A page's words count as its name does: «فرع» is the branches' page before a setting that only mentions a branch.
    { id: p.id, page: p, title: p.title, title_en: p.title_en, fields: [[wordsOf(p.title, p.title_en), 3], [wordsOf(p.words), 3], [wordsOf(p.intro, p.intro_en), 0.8]] }
  ));
  for (const s of sections) {
    const page = pageOf.get(s.page);
    if (!page) continue;
    if (s.title && s.title_en && s.words) {
      out.push({ id: `${s.page}/${s.id}`, page, title: s.title, title_en: s.title_en, fields: [[wordsOf(s.title, s.title_en), 3], [wordsOf(s.words), 2], within(page), [wordsOf(s.note, s.note_en), 0.8]] });
    }
    for (const setting of s.settings) {
      out.push({ id: setting.name, page, at: placeOf(page, s), title: setting.label, title_en: setting.label_en, setting, fields: [
        [wordsOf(setting.label, setting.label_en), 3],
        [wordsOf(setting.words, ...(setting.options ?? []).flatMap((o) => [o.label, o.label_en])), 2],
        within(page), [wordsOf(setting.help, setting.help_en), 0.8],
      ] });
    }
  }
  return out;
}

/** The same word but for one letter: another, a missing one, or one too many. */
function near(a: string, b: string): boolean {
  if (Math.abs(a.length - b.length) > 1 || a.length < 4) return false;
  let i = 0, j = 0, wrong = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) { i++; j++; continue; }
    if (++wrong > 1) return false;
    if (a.length >= b.length) i++;
    if (b.length >= a.length) j++;
  }
  return wrong + (a.length - i) + (b.length - j) <= 1;
}

const match = (typed: string, words: string[], loose: boolean) => Math.max(...forms(typed).map((asked) => (
  words.reduce((best, w) => Math.max(best, w === asked ? 3 : w.startsWith(asked) ? 2.4 : asked.length > 2 && w.includes(asked) ? 1.6 : loose && near(asked, w) ? 1 : 0), 0))));

function seek(entries: Entry[], asked: string[], loose: boolean): Entry[] {
  const found: [Entry, number][] = [];
  for (const entry of entries) {
    let score = 0;
    for (const word of asked) {
      const best = Math.max(...entry.fields.map(([words, counts]) => match(word, words, loose) * counts));
      if (!best) { score = 0; break; }
      score += best;
    }
    if (score) found.push([entry, score]);
  }
  // Of two that count the same, the one called exactly what was typed comes first.
  const called = ({ title, title_en }: Entry) => Number([title, title_en].some((name) => bare(split(name)) === bare(asked)));
  return found.sort((a, b) => b[1] - a[1] || called(b[0]) - called(a[0])).map(([entry]) => entry);
}

/** What `text` finds, the closest first; every word of it has to be somewhere in the entry. A wrong letter is
 * forgiven only when nothing else was found. */
export function find(entries: Entry[], text: string, most = 12): Entry[] {
  const asked = split(text);
  if (!asked.length) return [];
  const found = seek(entries, asked, false);
  return (found.length ? found : seek(entries, asked, true)).slice(0, most);
}

/** `title` in pieces, those that were searched for marked. */
export function marked(title: string, text: string): { text: string; hit: boolean }[] {
  const asked = split(text).flatMap(forms);
  return title.split(/(\s+)/).filter(Boolean).map((piece) => {
    return { text: piece, hit: wordsOf(piece).some((word) => asked.some((a) => word.startsWith(a) || (a.length > 2 && word.includes(a)))) };
  });
}

/** The first few of `words` that find something here, spelt right: what the box offers to try has to lead somewhere. */
export const offered = (entries: Entry[], words: string[], most = 3) => words.filter((word) => seek(entries, split(word), false).length).slice(0, most);
