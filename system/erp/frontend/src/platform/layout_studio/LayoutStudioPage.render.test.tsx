// @vitest-environment jsdom
import { it, expect, vi, beforeEach, afterEach } from "vitest";
import { createElement as h } from "react";
import { render, fireEvent, waitFor, cleanup, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import LayoutStudioPage from "./LayoutStudioPage";
import { useAuth } from "@/stores/auth";

// Pins the Layout Studio flow: superadmin-only, the editor starts from the effective layout,
// edits flip the draft chip on, saving PUTs the payload shape, publish POSTs, and the
// superadmin gate keeps everyone else out.

const layoutState = {
  defaults: { home: "pos.pos", menu: [], dashboard: [] },
  draft: null,
  published: null,
  effective: {
    home: "pos.pos",
    menu: [{ id: "main", label: "رئيسي", items: [{ screen: "pos.pos" }] }],
    dashboard: [{ id: "reporting.sales_today" }],
  },
  preview: { home: "pos.pos", menu: [], dashboard: [] },
  library: {
    screens: [{ id: "pos.pos", label: "الكاشير" }, { id: "pos.sales", label: "المبيعات" }],
    widgets: [{ id: "reporting.sales_today", label: "مبيعات اليوم" }],
  },
};

let puts: Array<{ path: string; body: unknown }> = [];
let posts: string[] = [];

const JSON_HEADERS = { "content-type": "application/json" };

function fetchMock(input: RequestInfo | URL, init?: RequestInit) {
  const url = String(input);
  const path = url.replace(/^https?:\/\/[^/]+/, "");
  if (init?.method === "PUT") {
    puts.push({ path, body: JSON.parse(String(init.body)) });
    return Promise.resolve(new Response(JSON.stringify({ ...layoutState, draft: (JSON.parse(String(init.body)) as { layout: unknown }).layout }), { status: 200, headers: JSON_HEADERS }));
  }
  if (init?.method === "POST") {
    posts.push(path);
    return Promise.resolve(new Response(JSON.stringify(layoutState), { status: 200, headers: JSON_HEADERS }));
  }
  if (path.includes("/settings/layout-studio/activities/")) {
    return Promise.resolve(new Response(JSON.stringify(layoutState), { status: 200, headers: JSON_HEADERS }));
  }
  if (path.endsWith("/settings/layout-studio/activities")) {
    return Promise.resolve(new Response(JSON.stringify([{ id: "retail", label: "تجزئة", family: "تجارة", roles: ["cashier"] }]), { status: 200, headers: JSON_HEADERS }));
  }
  if (path.endsWith("/settings/layout-studio/roles")) {
    return Promise.resolve(new Response(JSON.stringify([{ code: "cashier", label: "كاشير" }]), { status: 200, headers: JSON_HEADERS }));
  }
  return Promise.resolve(new Response("{}", { status: 404 }));
}

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(h(QueryClientProvider, { client: qc }, h(MemoryRouter, null, h(LayoutStudioPage))));
}

beforeEach(() => {
  puts = []; posts = [];
  vi.stubGlobal("fetch", fetchMock);
  useAuth.setState({ token: "t", user: { id: "u1", is_superadmin: true, full_name: "Ammar" } as never });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("renders the studio for a superadmin and saves a draft", async () => {
  const { getByText, getByDisplayValue, getAllByText, getAllByTitle, queryByText } = mount();
  await waitFor(() => expect(getByText("استوديو التخطيط")).toBeTruthy());
  expect(getByDisplayValue("رئيسي")).toBeTruthy(); // the effective menu group
  expect(getAllByText("مبيعات اليوم").length).toBeGreaterThan(0); // the dashboard widget (and the library entry)
  expect(queryByText("مسودة غير منشورة")).toBeNull(); // clean until an edit
  fireEvent.click(getByText("أضف مجموعة"));
  await waitFor(() => expect(getByText("مسودة غير منشورة")).toBeTruthy());
  fireEvent.click(getByText("حفظ المسودة"));
  await waitFor(() => expect(puts).toHaveLength(1));
  const body = puts[0].body as { layout: { menu: unknown[] } };
  expect(body.layout.menu).toHaveLength(2);
  expect(puts[0].path).toContain("/settings/layout-studio/activities/retail/draft");
  expect(puts[0].path).toContain("role=cashier");
  expect(getAllByTitle("حذف المجموعة").length).toBeGreaterThan(0);
});

it("publishes the saved draft", async () => {
  const { getByText } = mount();
  await waitFor(() => expect(getByText("استوديو التخطيط")).toBeTruthy());
  fireEvent.click(getByText("أضف مجموعة"));
  fireEvent.click(getByText("حفظ المسودة"));
  await waitFor(() => expect(puts).toHaveLength(1));
  fireEvent.click(getByText("نشر"));
  await waitFor(() => expect(posts.some((p) => p.includes("/publish"))).toBe(true));
});

it("keeps non-superadmins out", async () => {
  useAuth.setState({ token: "t", user: { id: "u2", is_superadmin: false, full_name: "Not Admin" } as never });
  mount();
  await new Promise((r) => setTimeout(r, 50));
  expect(screen.queryByText("استوديو التخطيط")).toBeNull();
});
