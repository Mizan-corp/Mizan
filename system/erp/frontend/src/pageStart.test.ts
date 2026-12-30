// How the ERP and the owner and admin panels start: from Mizan's own files only, and with words of their own when a file
// doesn't arrive. A font stylesheet on another host held the page blank until that host answered.
import { execSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
// @ts-expect-error jsdom comes without types
import { JSDOM } from "jsdom";
import { describe, expect, it } from "vitest";

const ROOT = fileURLToPath(new URL("../../../../", import.meta.url));
const read = (path: string) => readFileSync(ROOT + path, "utf8");
const PAGES = ["system/erp/frontend/index.html", "owner/frontend/index.html", "admin/frontend/index.html"];
// Shown inside Paymob's own payment page, on their host, so it can't hold a page of Mizan's.
const ELSEWHERE = ["owner/paymob/card.css"];
const FONTS_ELSEWHERE = [
  /@import\s+(?:url\(\s*)?["']?(?:https?:)?\/\//i,
  /@font-face[^}]*url\(\s*["']?(?:https?:)?\/\//i,
  /<link\b(?=[^>]*\brel="?(?:stylesheet|preload|preconnect|dns-prefetch))[^>]*\bhref="?(?:https?:)?\/\//i,
  /fonts\.(?:googleapis|gstatic)\.com/i,
];
const asksElsewhere = (text: string) => FONTS_ELSEWHERE.some((r) => r.test(text));

describe("how the apps start", () => {
  it("no page or stylesheet asks another host for its fonts", () => {
    const files = execSync('git ls-files -co --exclude-standard "*.css" "*index.html"', { cwd: ROOT, encoding: "utf8" }).trim().split("\n");
    expect(files).toEqual(expect.arrayContaining([...PAGES, "system/core/frontend/src/fonts.css"]));
    expect(files.filter((f) => !ELSEWHERE.includes(f) && existsSync(ROOT + f) && asksElsewhere(read(f)))).toEqual([]);
    for (const policy of ["deploy/server/nginx.conf", "system/core/backend/app/onprem/server.py"]) expect(read(policy), policy).not.toMatch(/fonts\.(googleapis|gstatic)\.com/);
  });

  it("sees each way of asking", () => {
    for (const text of ['@import url("https://a.b/c.css");', '@import "//a.b/c.css";', '@font-face { src: url(https://a.b/c.woff2) }',
      '<link\n href="https://a.b/c.css"\n rel="stylesheet" />', '<link rel="preconnect" href="https://a.b" crossorigin />']) expect(asksElsewhere(text), text).toBe(true);
    expect(asksElsewhere('@import "./fonts.css"; @font-face { src: url("./a.woff2") } <link rel="icon" href="/icon.svg" />')).toBe(false);
  });

  it("every font file a stylesheet names is there", () => {
    for (const sheet of ["system/core/frontend/src/fonts.css", "system/core/frontend/src/fonts-serif.css", "admin/frontend/src/fonts.css"]) {
      const names = [...read(sheet).matchAll(/url\("\.\/([^"]+)"\)/g)].map((m) => m[1]);
      expect(names.length).toBeGreaterThan(0);
      for (const n of names) expect(existsSync(ROOT + sheet.replace(/[^/]+$/, n)), n).toBe(true);
    }
  });

  it("the three pages carry the same start script, before anything else that loads, and the content policy allows it", () => {
    const scripts = PAGES.map((p) => [...read(p).matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]));
    expect(scripts.map((s) => s.length)).toEqual([1, 1, 1]);
    expect(new Set(scripts.flat()).size).toBe(1);
    const hash = `'sha256-${createHash("sha256").update(scripts[0][0]).digest("base64")}'`;
    const policies = [...read("deploy/server/nginx.conf").matchAll(/map \$host \$mizan_csp_(?:erp|panel) \{\s*default "([^"]+)"/g)].map((m) => m[1]);
    expect(policies).toHaveLength(2);
    for (const p of policies) expect(p).toContain(`script-src 'self' ${hash}`);
  });
});

describe("the start script", () => {
  /** The ERP's page as it is built: its script, a stylesheet and the app's file, none of which has arrived. `first` and `last`: what
   *  somebody else put in it, in the head before Mizan's files and at the end of the page. */
  async function opened(retried = false, { first = "", last = "", type = "module" } = {}) {
    const script = /<script>([\s\S]*?)<\/script>/.exec(read(PAGES[0]))![1];
    const timers: { run: () => void; ms: number }[] = [];
    const { window } = new JSDOM(`<!doctype html><html><head><script>${script}</script>${first}<script type="${type}" src="/assets/index-a.js"></script>
      <link rel="stylesheet" href="/assets/index-a.css"></head><body><div id="root"></div>${last}</body></html>`, {
      url: "https://app.example/c/shop/login", runScripts: "dangerously",
      beforeParse(w: Window & typeof globalThis) {
        w.fetch = () => new Promise(() => {});
        if (retried) w.sessionStorage.setItem("mizan.retried", String(Date.now()));
        w.setTimeout = ((run: () => void, ms: number) => timers.push({ run, ms })) as unknown as typeof w.setTimeout;
      },
    });
    if (window.document.readyState !== "complete") await new Promise((done) => window.addEventListener("load", done));
    const [style, entry] = [window.document.querySelector('link[href^="/assets/"]')!, window.document.querySelector('script[src^="/assets/"]')!];
    // Chrome gives the link a stylesheet either way, an empty one when it failed.
    const end = (e: Element, how: "load" | "error") => { if (e === style) Object.defineProperty(style, "sheet", { value: {}, configurable: true }); e.dispatchEvent(new window.Event(how)); };
    return { style, entry, arrive: (e: Element) => end(e, "load"), drop: (e: Element) => end(e, "error"), timers,
      other: window.document.querySelector("[data-other]")!,
      draw: async () => { window.document.getElementById("root")!.append(window.document.createElement("main")); await Promise.resolve(); },
      wait: () => timers.filter((t) => t.ms === 20000).forEach((t) => t.run()),
      words: () => window.document.querySelector("[role=alert]")?.textContent ?? "" };
  }

  it("says so while a stylesheet holds the page blank, and leaves when it arrives", async () => {
    const page = await opened();
    page.arrive(page.entry);
    page.wait();
    expect(page.words()).toContain("ميزان ما فتحش");
    page.arrive(page.style);
    expect(page.words()).toBe("");
  });

  it("a stylesheet dropped is tried once again, and never covers the app after that", async () => {
    const first = await opened();
    first.drop(first.style);
    expect(first.timers.some((t) => t.ms === 1000)).toBe(true);
    const second = await opened(true);
    second.drop(second.style);
    second.arrive(second.entry);
    expect(second.words()).toBe("");
    await second.draw();
    second.wait();
    expect(second.words()).toBe("");
  });

  it("tries once by itself before it says anything, and says it the second time", async () => {
    const first = await opened();
    first.drop(first.entry);
    expect([first.words(), first.timers.some((t) => t.ms === 1000)]).toEqual(["", true]);
    const second = await opened(true);
    second.drop(second.entry);
    expect(second.words()).toContain("جرّب تاني");
  });

  it("never speaks over an app that started, whatever is lost after", async () => {
    const page = await opened(true);
    page.arrive(page.style);
    page.arrive(page.entry);
    page.drop(page.entry);
    page.drop(page.style);
    page.wait();
    expect(page.words()).toBe("");
  });

  // r705: Cloudflare put its counter after Mizan's file, the content policy blocked it, and every page was covered.
  const BEACON = '<script data-other type="module" src="https://static.cloudflareinsights.com/beacon.min.js/v1"></script>';
  const OTHERS = {
    "Cloudflare's counter": BEACON,
    "a script Cloudflare serves from the shop's own address": '<script data-other type="module" src="/cdn-cgi/scripts/a/assets/index-b.js"></script>',
    "a stylesheet from outside": '<link data-other rel="stylesheet" href="https://elsewhere.example/assets/a.css">',
  };
  for (const [what, tag] of Object.entries(OTHERS)) for (const where of ["first", "last"] as const) for (const how of ["dropped", "arrived"] as const)
    it(`${what}, ${where} in the page and ${how}, changes nothing`, async () => {
      for (const retried of [false, true]) {
        const page = await opened(retried, { [where]: tag });
        (how === "dropped" ? page.drop : page.arrive)(page.other);
        expect([page.words(), page.timers.some((t) => t.ms === 1000)]).toEqual(["", false]);
        page.arrive(page.style);
        page.arrive(page.entry);
        page.wait();
        expect(page.words()).toBe("");
      }
      const lost = await opened(true, { [where]: tag });
      (how === "dropped" ? lost.drop : lost.arrive)(lost.other);
      lost.drop(lost.entry);
      expect(lost.words()).toContain("ميزان ما فتحش");
    });

  it("once the app has drawn itself it is never covered, whatever became of its files", async () => {
    const page = await opened(true);
    await page.draw();
    page.drop(page.entry);
    page.drop(page.style);
    page.wait();
    expect(page.words()).toBe("");
  });

  it("leaves by itself when the app draws after all", async () => {
    const page = await opened(true);
    page.drop(page.entry);
    expect(page.words()).toContain("ميزان ما فتحش");
    await page.draw();
    expect(page.words()).toBe("");
  });

  it("isn't covered when somebody on the way changed its script's type, as Cloudflare's Rocket Loader does", async () => {
    const page = await opened(false, { type: "a1b2-module" });
    await page.draw();
    page.wait();
    expect(page.words()).toBe("");
  });
});
