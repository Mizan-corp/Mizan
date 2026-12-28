// A shop opened from the owner panel, or left open past its cookie, has the session's token and nothing else. A
// request that doesn't send it is refused with 401, on that shop only. Use `api` (@/lib/api); the site's own
// clients add the token with siteRequestHeaders().
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = __dirname;
/** No session belongs in these: the public shop page, and the app's own files. */
const NO_SESSION = ["activities/general/modules/storefront/public/PublicStorefrontPage.tsx", "main.tsx"];

describe("requests to the API", () => {
  it("carry the session's token", () => {
    const direct = (readdirSync(SRC, { recursive: true }) as string[])
      .map((file) => file.replaceAll("\\", "/"))
      .filter((file) => /\.tsx?$/.test(file) && !/\.test\.tsx?$/.test(file))
      .filter((file) => /\bfetch\(/.test(readFileSync(join(SRC, file), "utf8")));
    expect(direct).toEqual(expect.arrayContaining(NO_SESSION)); // the search still finds them
    expect(direct.filter((file) => !NO_SESSION.includes(file) && !readFileSync(join(SRC, file), "utf8").includes("siteRequestHeaders("))).toEqual([]);
  });
});
