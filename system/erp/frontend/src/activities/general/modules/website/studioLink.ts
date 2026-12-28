// The standalone Studio bundle is served same-origin (deploy/studio-test/package.py:
// studio-preview.html is the deployment's root entry; /studio/* is the older
// experimental prototype, kept for prior-route compatibility but never launched).
// The workspace session cookie carries the sign-in across the new tab; the page id
// rides in the query string, never a token.
const STUDIO_URL: string =
  (import.meta.env.VITE_STUDIO_URL as string | undefined) ?? "/studio-preview.html";

export function studioLaunchUrl(pageId?: string): string {
  return pageId ? `${STUDIO_URL}?page=${encodeURIComponent(pageId)}` : STUDIO_URL;
}

/** The Studio on a page with the site's data beside it: what the site reads from the modules. */
export function openStudioData(pageId: string): void {
  window.open(`${studioLaunchUrl(pageId)}&panel=data`, "_blank", "noopener,noreferrer");
}

/** The Studio, on a page when given one, in a new tab. */
export function openStudio(pageId?: string): void {
  window.open(studioLaunchUrl(pageId), "_blank", "noopener,noreferrer");
}
