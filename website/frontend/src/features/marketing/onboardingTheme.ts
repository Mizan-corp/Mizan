// Which theme a new workspace starts on.
//
// The approved identity is the platform's own theme (`mizan`), so a new user sees it without
// choosing anything. Each activity recommends themes, and those stay visible as suggestions in
// the wizard's picker; a recommendation is not a default.
export const PLATFORM_THEME = "mizan";

/** The theme the wizard starts on: the current pick when the server still ships it, else the
 *  platform theme, else whatever the current pick was. */
export function initialTheme(
  full: Record<string, unknown> | undefined,
  current: string,
): string {
  if (full && current in full) return current;
  if (full && PLATFORM_THEME in full) return PLATFORM_THEME;
  return current;
}
