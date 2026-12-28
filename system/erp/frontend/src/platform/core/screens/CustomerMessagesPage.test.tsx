// @vitest-environment jsdom
// The messages waiting for one tap: opening one marks it sent, dropping one takes it off, and each says where to find it again.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api }));
vi.mock("@app/lib/tenant", async () => ({ TenantLink: (await import("react-router-dom")).Link }));

import { ApiError } from "@/lib/api";
import { setUILang } from "@app/platform/site/studio/uiStrings";
import CustomerMessagesPage from "./CustomerMessagesPage";

const ORDER = {
  id: "m1", record: "website_order", record_id: "o1", message: "order.confirmed", name: "أكدنا الطلب", name_en: "Order confirmed",
  text: "أهلاً سارة، أكدنا طلبك.", text_en: "Hello Sara, your order is confirmed.", whatsapp: "201001234567", lang: null,
  customer: "سارة", ref: "WEB-1", link: "/website/orders?order=o1", since: "2026-12-28T09:00:00+00:00",
};
const TICKET = {
  ...ORDER, id: "m2", record: "repair_ticket", record_id: "t1", message: "repair.ready", name: "الجهاز جاهز", name_en: "Device is ready",
  text: "جهازك جاهز.", text_en: "Your device is ready.", lang: "en", customer: "Omar", ref: "MNT-7K3Q", link: "/repairs/tickets/t1",
};
let waiting: unknown[];
const show = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><CustomerMessagesPage /></MemoryRouter>
  </QueryClientProvider>);
// The first screen of the file can take longer than the usual second on a busy machine.
const card = async (name: string) => within((await screen.findByRole("heading", { name }, { timeout: 10_000 })).closest("li") as HTMLElement);

beforeEach(() => {
  waiting = [ORDER, TICKET];
  api.get.mockImplementation(async () => ({ items: waiting }));
  api.post.mockResolvedValue({ ok: true });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); setUILang("ar"); });

it("opens WhatsApp with the text in the customer's language, then says it is marked sent and where it is", async () => {
  show();
  const link = (await card("Omar")).getByRole("link", { name: "افتح واتساب" });
  expect(link.getAttribute("href")).toBe(`https://wa.me/201001234567?text=${encodeURIComponent("Your device is ready.")}`);
  waiting = [ORDER];
  fireEvent.click(link);
  await waitFor(() => expect(screen.queryByRole("heading", { name: "Omar" })).toBeNull());
  expect(api.post).toHaveBeenCalledWith("/customer-messages/opened", { record: "repair_ticket", record_id: "t1", message: "repair.ready", lang: "en" });
  const said = within(screen.getByRole("status"));
  expect(screen.getByRole("status").textContent).toContain("إنها اتبعتت");
  expect(said.getByRole("link", { name: "MNT-7K3Q" }).getAttribute("href")).toBe("/repairs/tickets/t1");
});

it("sends in the language the person picks", async () => {
  show();
  const order = await card("سارة");
  fireEvent.click(order.getByRole("button", { name: "تغيير" }));
  fireEvent.click(order.getByRole("button", { name: "English" }));
  expect(order.getByText("Hello Sara, your order is confirmed.")).toBeTruthy();
  fireEvent.click(order.getByRole("link", { name: "افتح واتساب" }));
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/customer-messages/opened", expect.objectContaining({ record_id: "o1", lang: "en" })));
});

it("drops one the shop won't send, and says so when it couldn't", async () => {
  show();
  api.post.mockRejectedValueOnce(new Error("offline"));
  const order = await card("سارة");
  fireEvent.click(order.getByRole("button", { name: "مش هبعتها" }));
  expect((await order.findByRole("alert")).textContent).toBe("مقدرناش نشيل الرسالة. جرّب تاني.");
  waiting = [TICKET];
  fireEvent.click(order.getByRole("button", { name: "مش هبعتها" }));
  await waitFor(() => expect(screen.queryByRole("heading", { name: "سارة" })).toBeNull());
  expect(api.post).toHaveBeenLastCalledWith("/customer-messages/waiting/m1/drop", {});
  expect(screen.getByRole("status").textContent).toContain("شيلنا رسالة");
});

it("reads in English on an English screen, with nothing left in Arabic but the customer's name", async () => {
  setUILang("en");
  show();
  await card("Omar");
  const left = (document.body.textContent ?? "").replaceAll("سارة", "").replaceAll("عربي", "").replace(ORDER.text.replaceAll("سارة", ""), "");
  expect(left).not.toMatch(/[\u0600-\u06ff]/);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Messages to send");
});

it("says when nothing waits, and when the account sends none", async () => {
  waiting = [];
  show();
  await screen.findByText("مفيش رسايل مستنية");
  cleanup();
  api.get.mockRejectedValue(new ApiError(403, "ليس لديك صلاحية"));
  show();
  await screen.findByText("حسابك مش بيبعت رسايل للعملاء");
});
