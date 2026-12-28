// Website: this module's API calls (paths under /modules/website), used by its screens.
export const API_BASE: string = (import.meta.env.VITE_API_URL as string | undefined) ?? "/api";

/** Orders, messages and sign-in codes arrive while the screen is closed: each visit asks again, and shows
 * the last answer meanwhile. */
export const LIVE = { staleTime: 0 } as const;

/** A query as ListState's three states: a retry after a failure loads again. */
export function listStatus(q: { isPending: boolean; isError: boolean; isFetching: boolean }): "loading" | "error" | "ready" {
  if (q.isPending || (q.isError && q.isFetching)) return "loading";
  return q.isError ? "error" : "ready";
}
