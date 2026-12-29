// @vitest-environment jsdom
// Opening a screen mounts it once, at once: what is typed in it from the first moment stays, what it
// asks the server for is asked once, and it comes in with the same rise and fade.
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { lazy, useEffect } from "react";
import { Link, MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

vi.mock("@/stores/auth", () => {
  const session = { token: "t", user: { id: "u1", full_name: "Ahmed", roles: [] }, tenant: { id: "t1", slug: "shop", name: "محل النور" }, can: () => false, setUser: vi.fn() };
  return { useAuth: Object.assign((sel?: (s: typeof session) => unknown) => (sel ? sel(session) : session), { getState: () => session }) };
});
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: {
    get: vi.fn(async (path: string) => {
      if (path === "/settings/screens") return { home: "/", custom: false, shell: null, dashboard: [], screens: [], menu: [] };
      if (path === "/modules") return { active_modules: [], catalog: [], presets: [], families: [] };
      if (path === "/settings/pages") return { groups: [], pages: [], sections: [], values: {}, now: {}, checks: [] };
      return [];
    }),
    post: vi.fn(async () => ({})),
  },
}));
vi.mock("@app/lib/tenant", () => ({
  HOST_WORKSPACE: false,
  useTenantNav: () => {
    const at = useLocation().pathname;
    return { tenantTo: (p: string) => p, isPathActive: (p: string) => at === p || at.startsWith(`${p}/`) };
  },
}));
vi.mock("@app/components/AppearanceSettingsModal", () => ({ AppearanceSettingsModal: () => null }));
vi.mock("@app/components/OnPremLicenceBanner", () => ({ OnPremLicenceBanner: () => null }));

import { Guard } from "@app/App";
import Shell from "./AppShell";

afterEach(() => { cleanup(); localStorage.clear(); });

const mounted = vi.fn(), asked = vi.fn(async () => "items");
function Till() {
  useEffect(() => { mounted(); }, []);
  useQuery({ queryKey: ["items"], queryFn: asked });
  return <input aria-label="scan" autoFocus />;
}
const rest = () => new Promise((done) => setTimeout(done, 600)); // longer than any transition

const Settings = () => (useLocation().pathname.endsWith("two") ? <Till /> : <Link to="/settings/two">open</Link>);
it.each([["a screen", "/sales"], ["another page of Settings", "/settings/one"]])("mounts %s once, and keeps what was typed at once", async (_, from) => {
  vi.clearAllMocks();
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[from]}>
        <Routes><Route element={<Shell />}><Route path="sales" element={<Link to="/till">open</Link>} /><Route path="till" element={<Till />} /><Route path="settings/*" element={<Settings />} /></Route></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const moving = () => container.querySelector<HTMLElement>("main > div")!.style;
  expect(moving().opacity).not.toBe("0"); // the first screen is simply there
  fireEvent.click(screen.getByText("open"));

  const scan = screen.getByRole("textbox", { name: "scan" }) as HTMLInputElement; // there already, no wait
  expect(moving().opacity).toBe("0");
  expect(moving().transform).toContain("translateY(8px)");
  expect(document.activeElement).toBe(scan);
  fireEvent.change(scan, { target: { value: "6221033101" } });
  await rest();
  expect(screen.getByRole("textbox", { name: "scan" })).toBe(scan);
  expect(scan.value).toBe("6221033101");
  expect(document.activeElement).toBe(scan);
  expect(moving().opacity).toBe("1");
  expect(mounted).toHaveBeenCalledTimes(1);
  expect(asked).toHaveBeenCalledTimes(1);
});

it("keeps a settings page as it is while one moves within it: from one person to the next", async () => {
  vi.clearAllMocks();
  const Staff = () => <><Link to={useLocation().pathname.replace("ahmed", "mona")}>open</Link><Till /></>;
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/settings/staff/ahmed"]}>
        <Routes><Route element={<Shell />}><Route path="settings/*" element={<Staff />} /></Route></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  fireEvent.change(screen.getByRole("textbox", { name: "scan" }), { target: { value: "mo" } });
  fireEvent.click(screen.getByText("open"));
  expect(screen.getByText("open").getAttribute("href")).toBe("/settings/staff/mona");
  expect((screen.getByRole("textbox", { name: "scan" }) as HTMLInputElement).value).toBe("mo");
  expect(container.querySelector<HTMLElement>("main > div")!.style.opacity).not.toBe("0");
  expect(mounted).toHaveBeenCalledTimes(1);
});

it("leaves the old screen up while the next one's code is on its way: no loader, no jump to the top", async () => {
  vi.clearAllMocks();
  let arrive = () => {};
  const Later = lazy(() => new Promise<{ default: typeof Till }>((done) => { arrive = () => done({ default: Till }); }));
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/sales"]}>
        <Routes><Route element={<Shell />}><Route path="sales" element={<Link to="/till">open</Link>} /><Route path="till" element={<Guard perm=""><Later /></Guard>} /></Route></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const main = container.querySelector<HTMLElement>("main")!;
  fireEvent.click(screen.getByText("open"));
  await rest();
  expect(screen.getByText("open").closest<HTMLElement>("main > div")!.style.display).not.toBe("none");
  expect(main.querySelector(".animate-spin")).toBeNull();

  await act(async () => { arrive(); });
  expect(await screen.findByRole("textbox", { name: "scan" })).toBe(document.activeElement);
  expect(main.querySelector<HTMLElement>(":scope > div")!.style.opacity).not.toBe("1"); // and it comes in like any other
  await rest();
  expect(mounted).toHaveBeenCalledTimes(1);
});
