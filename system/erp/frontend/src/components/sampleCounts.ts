// «45 فاتورة و60 صنف و12 عميل»: how much sample data, in the owner's words. Arabic counts one, two,
// three to ten, and more, each its own way; English one and more. The words are each module's own.
import type { Locale } from "@/i18n";
import { moduleDefinitions } from "@app/framework/registry";
import { countForm } from "@app/lib/countForm";
import { erpFormat } from "@app/lib/erpStrings";

const words = () => moduleDefinitions
  .flatMap((m) => Object.entries(m.samples?.counts ?? {}).map(([table, w]) => ({ table, module: m, ...w })))
  .sort((a, b) => a.rank - b.rank);

export function sampleCount(locale: Locale, table: string, n: number): string {
  const w = words().find((x) => x.table === table);
  if (!w) return "";
  return (locale === "en" ? w.en[n === 1 ? 0 : 1] : w.ar[countForm(n)]).replace("{n}", String(n));
}

/** The counts above zero as one phrase, or "" when there are none. */
export function sampleList(locale: Locale, counts: Record<string, number | undefined>): string {
  const parts = words().flatMap(({ table }) => (counts[table] ? [sampleCount(locale, table, counts[table])] : []));
  if (locale !== "en") return parts.join(" و");
  return parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
}

/** What the modules' backends noted about the removal, each in its module's words. */
export function sampleNotes(locale: Locale, notes: Record<string, Record<string, string | number>>): string[] {
  const modules = [...new Set(words().map((w) => w.module))];
  return modules.flatMap((m) => (notes[m.id] && m.samples?.note
    ? [m.samples.note(notes[m.id], { tf: (ar, vars) => erpFormat(locale, ar, vars), count: (table, n) => sampleCount(locale, table, n) })]
    : []));
}
