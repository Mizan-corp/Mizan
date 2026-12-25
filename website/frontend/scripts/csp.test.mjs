import { createHash } from "node:crypto";
import { describe, expect, it } from "vitest";
import { inlineSources, nginxMap } from "./csp.mjs";

const hash = (s) => `'sha256-${createHash("sha256").update(s).digest("base64")}'`;

const PAGE = `<!doctype html><html><head>
<script type="application/ld+json" data-seo>{"@context":"https://schema.org"}</script>
<link rel="preload" href="/assets/index.css" onload="this.rel='stylesheet'" as="style">
<script type="module" crossorigin src="/assets/index.js"></script>
</head><body><div id="root"><p>onclick="not markup"</p></div>
<script>requestAnimationFrame(function(){$RT=performance.now()})</script>
<script type="module">const go=()=>{import("/assets/index.js")};go();</script>
</body></html>`;

describe("the website's inline code for its CSP", () => {
  it("hashes the inline scripts that run, and only those", () => {
    const { scripts } = inlineSources(PAGE);
    expect([...scripts].sort()).toEqual(
      [hash("requestAnimationFrame(function(){$RT=performance.now()})"), hash('const go=()=>{import("/assets/index.js")};go();')].sort(),
    );
  });

  it("hashes the inline event handlers by their attribute value", () => {
    expect([...inlineSources(PAGE).handlers]).toEqual([hash("this.rel='stylesheet'")]);
    expect([...inlineSources(`<link onload="this.media=&#39;all&#39;">`).handlers]).toEqual([hash("this.media='all'")]);
  });

  it("writes one nginx map for the whole build, handlers behind 'unsafe-hashes'", () => {
    const map = nginxMap([PAGE, "<script>other()</script>", PAGE]);
    const line = map.split("\n").find((l) => l.startsWith("map "));
    expect(line).toMatch(/^map \$host \$mizan_site_inline \{ default "[^"]*"; \}$/);
    const sources = line.match(/"([^"]*)"/)[1].split(" ");
    expect(sources).toHaveLength(5);
    expect(sources).toContain(hash("other()"));
    expect(sources.indexOf("'unsafe-hashes'")).toBe(sources.indexOf(hash("this.rel='stylesheet'")) - 1);
    expect(sources).not.toContain("'unsafe-inline'");
  });
});
