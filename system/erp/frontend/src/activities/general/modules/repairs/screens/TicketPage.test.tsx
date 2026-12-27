// @vitest-environment jsdom
// One repair ticket's page: what it shows of the ticket, in both languages; who may move or cancel it;
// and a ticket that isn't there.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

const state = vi.hoisted(() => ({ manage: true, get: vi.fn(), history: vi.fn(), setStage: vi.fn(), cancel: vi.fn() }));
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: (s: { can: (p: string) => boolean }) => unknown) => sel({ can: (p) => p !== "repairs:manage" || state.manage }),
}));
vi.mock("../api", () => ({ createRepairsClient: () => state }));

import { SiteApiError } from "@app/platform/site/studio/sitePages";
import { setUILang } from "@app/platform/site/studio/uiStrings";
import TicketPage from "./TicketPage";

const ITEM = {
  id: "t1", tracking_code: "MNT-7K3Q9X2M", customer_name: "Sara Ali", customer_phone: "01001234567", device_label: "Lenovo IdeaPad 3",
  fault: "Broken screen", stage: "waiting_parts", step: 2, step_key: "waiting_parts", public_note: "The screen arrives Sunday", internal_note: "Ordered",
  extra: { brand: "Lenovo", accessories: ["charger"] }, moves: [{ id: "repairing", how: "forward" }, { id: "cancelled", how: "cancel" }],
  cancelled: false, created_at: "2026-12-20T09:00:00+00:00", updated_at: "2026-12-21T09:00:00+00:00",
};
const stage = (id: string, name: string, name_en: string, kind: string) => ({ id, name, name_en, kind, hidden: false });
const DETAIL = {
  item: ITEM, label_from: [],
  stages: [stage("received", "تم الاستلام", "Received", "open"), stage("waiting_parts", "بانتظار قطع غيار", "Waiting for parts", "waiting"),
    stage("repairing", "جارٍ الإصلاح", "Repairing", "active"), stage("cancelled", "ملغي", "Cancelled", "cancelled")],
  fields: [{ key: "brand", label: "الماركة", label_en: "Brand", type: "text" },
    { key: "accessories", label: "المستلم", label_en: "Received with it", type: "multi_choice", options: [{ value: "charger", label: "شاحن", label_en: "Charger" }] }],
};
const open = () => render(
  <MemoryRouter initialEntries={["/repairs/tickets/t1"]}>
    <Routes><Route path="/repairs/tickets/:ticketId" element={<TicketPage />} /></Routes>
  </MemoryRouter>);

beforeEach(() => {
  state.manage = true;
  state.get.mockResolvedValue(DETAIL);
  state.history.mockResolvedValue({ items: [{ from: "received", to: "waiting_parts", name: "x", name_en: null, public_note: null, internal_note: null, user_name: "Omar", at: ITEM.updated_at }] });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); setUILang("ar"); });

describe("a repair ticket's page", () => {
  it("shows the ticket, its fields, notes and moves, all in English on an English screen", async () => {
    setUILang("en");
    open();
    await screen.findByRole("heading", { name: "Lenovo IdeaPad 3" });
    expect(state.get).toHaveBeenCalledWith("t1");
    for (const text of ["MNT-7K3Q9X2M", "Sara Ali", "Broken screen", "The screen arrives Sunday", "Ordered", "Brand", "Lenovo", "Received with it", "Charger"]) {
      expect(screen.getAllByText(text).length, text).toBeGreaterThan(0);
    }
    await screen.findByText(/Omar/);
    expect((document.body.textContent ?? "").match(/[\u0600-\u06FF]+/g)).toBeNull();
  });

  it("moves it, and shows the new stage and its history again", async () => {
    state.setStage.mockResolvedValue({ ok: true, item: { ...ITEM, stage: "repairing", updated_at: "2026-12-22T09:00:00+00:00" } });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "تغيير المرحلة" }));
    fireEvent.click(await screen.findByRole("radio", { name: "جارٍ الإصلاح" }));
    fireEvent.click(screen.getByRole("button", { name: "حفظ المرحلة" }));
    await waitFor(() => expect(state.setStage).toHaveBeenCalledWith("t1", { stage: "repairing", public_note: "The screen arrives Sunday", internal_note: "Ordered" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getAllByText("جارٍ الإصلاح").length).toBeGreaterThan(0);
  });

  it("offers no change to a role that only reads tickets", async () => {
    state.manage = false;
    open();
    await screen.findByRole("heading", { name: "Lenovo IdeaPad 3" });
    expect(screen.queryByRole("button", { name: "تغيير المرحلة" })).toBeNull();
    expect(screen.queryByRole("button", { name: "إلغاء التذكرة" })).toBeNull();
  });

  it("says when there is no such ticket", async () => {
    state.get.mockRejectedValue(new SiteApiError(404, "التذكرة غير موجودة"));
    open();
    await screen.findByText("التذكرة مش موجودة");
  });
});
