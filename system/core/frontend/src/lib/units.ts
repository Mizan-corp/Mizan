import data from "../../../backend/app/catalog/units.json";

/** The units people type for products, as they are counted: two of them, and three to ten. The server's words read the
 * same file (app/framework/units.py). */
export const UNITS: Record<string, { two: string; few: string } | undefined> = data;
