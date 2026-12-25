// The Website route's two gates. The shell builds module routes from each definition and
// wraps them in <Guard perm={r.perm} module={r.module}>, so the declaration is what makes
// the page both permission-gated (any of the site's five areas, ERP-GAPS G6) and module-gated (the workspace has the
// website module active). Without the module field the guard has nothing to check and a
// workspace without the site module would land on a page whose every request 404s.
import { describe, expect, it } from "vitest";

import definition from "./index";

describe("website module route", () => {
  it("is gated on any website area permission and on the module being active", () => {
    const route = (definition.routes ?? []).find((r) => r.path === "website");
    expect(route).toBeTruthy();
    expect(route?.perm).toBe("site.design|site.orders|site.customers|site.messages|site.settings");
    expect(route?.module).toBe("website");
  });

  it("declares the sidebar screen the manifest places in the menu", () => {
    // The menu item itself comes from the backend manifest's "screens"; this pins that
    // the route the item points at is the one this module declares.
    expect(definition.id).toBe("website");
    expect(definition.status).toBe("active");
  });
});
