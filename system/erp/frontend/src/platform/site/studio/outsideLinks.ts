// The outside addresses a public page may link to (owner decision, 23 Dec 2026). Mirrors
// system/core/backend/app/platform/site/outside_links.py, which publish, make-public and the
// public site enforce: WhatsApp, Google Maps, Facebook and Instagram over https, plus tel: and
// mailto:. Everything else off the site is refused. Keep both lists identical.

/** Whole hosts: any path on them is allowed. */
const TRUSTED_HOSTS = new Set([
 'wa.me','api.whatsapp.com',
 'maps.google.com','maps.app.goo.gl',
 'facebook.com','www.facebook.com','m.facebook.com','fb.com','www.fb.com',
 'instagram.com','www.instagram.com',
]);
/** Hosts allowed only under one path: Google Maps on google.com and its goo.gl short links, and a shop's
 * Google review page. */
const MAPS_PATHS: Record<string,string> = {'google.com':'/maps','www.google.com':'/maps','goo.gl':'/maps'};
const TRUSTED_PATHS: Record<string,string> = {...MAPS_PATHS,'g.page':'/r','search.google.com':'/local/writereview'};

function parse(value: unknown): URL|null {
 if (typeof value !== 'string' || !value || value.length > 2000 || /[\x00-\x20\x7f\\]/.test(value)) return null;
 try { const u = new URL(value); return u.username || u.password ? null : u; } catch { return null; }
}

/** An https address on one of the allowed hosts (WhatsApp, Google Maps, Facebook, Instagram). */
export function trustedWebLink(value: unknown): boolean {
 const u = parse(value);
 if (!u || u.protocol !== 'https:' || !u.hostname || (u.port && u.port !== '443')) return false;
 const host = u.hostname.toLowerCase();
 if (TRUSTED_HOSTS.has(host)) return true;
 const prefix = TRUSTED_PATHS[host];
 return !!prefix && (u.pathname === prefix || u.pathname.startsWith(prefix + '/'));
}

/** A Google Maps address the shop copied (the address & hours section's «افتح الخريطة»). */
export function googleMapsLink(value: unknown): boolean {
 if (!trustedWebLink(value)) return false;
 const host = new URL(value as string).hostname.toLowerCase();
 return host === 'maps.google.com' || host === 'maps.app.goo.gl' || host in MAPS_PATHS;
}

/** The attributes a trusted outside link carries on the site: a new tab, telling the other site nothing. */
export function newTabProps(href: unknown): {target?: '_blank'; rel?: string} {
 return trustedWebLink(href) ? {target: '_blank', rel: 'noopener noreferrer'} : {};
}
