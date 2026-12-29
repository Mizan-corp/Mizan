// A product's unit in the screen's language. The same names as on paper (platform/printing/sheet.py, UNITS_EN).
export const UNITS_EN: Record<string, string> = {
  "قطعة": "pcs", "علبة": "box", "كيلو": "kg", "كيلوجرام": "kg", "كجم": "kg", "كغ": "kg", "جرام": "g", "جم": "g", "طن": "ton",
  "متر": "m", "م": "m", "سم": "cm", "متر مربع": "m²", "م2": "m²", "متر مكعب": "m³", "م3": "m³", "لتر": "L", "ل": "L", "مل": "ml",
  "ياردة": "yd", "قدم": "ft",
};

/** One of Mizan's own units in English on an English screen; the shop's own, as typed. */
export function unitName(unit: string | null | undefined, en: boolean): string {
  const said = (unit ?? "").trim();
  if (en && said === "عدد") return "pcs"; // on paper it is left out
  return (en && Object.hasOwn(UNITS_EN, said) && UNITS_EN[said]) || said;
}
