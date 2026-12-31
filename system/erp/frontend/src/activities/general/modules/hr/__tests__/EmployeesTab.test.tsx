// @vitest-environment jsdom
// A salary typed 3500,5 was saved as 35005 (28 Dec 2026).
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";

const api = vi.hoisted(() => ({ get: vi.fn(async (path: string) => (path === "/hr/employees/accounts" ? { items: [], counts_from: "2026-11-01" } : path === "/hr/employees" ? { items: [], total: 0, page: 1, pages: 1 } : [])), post: vi.fn(async () => ({})), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => true, user: { is_manager: true } }) }));

import { EmployeesTab } from "../components/EmployeesTab";

afterEach(cleanup);

it("saves the salary that was typed, and waits for one it can't read", async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><EmployeesTab /></ToastProvider></MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getAllByRole("button", { name: /موظف جديد/ })[0]);
  fireEvent.change(screen.getByLabelText(/^الاسم/), { target: { value: "سيد" } });
  const salary = screen.getByLabelText<HTMLInputElement>(/الراتب/);
  const save = () => document.querySelector<HTMLButtonElement>("[role=dialog] button[type=submit]")!;

  fireEvent.change(salary, { target: { value: "تلات آلاف" } });
  expect(screen.getByRole("alert").textContent).toBe("اكتبه بالأرقام، 33.50 مثلًا.");
  expect(save().disabled).toBe(true);
  expect(screen.getByText("عشان تكمّل: الراتب")).toBeTruthy();

  fireEvent.change(salary, { target: { value: "3500,5" } });
  fireEvent.click(save());
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/hr/employees", expect.objectContaining({ monthly_salary: "3500.50" })));
});

it("offers a new employee once on an empty page", async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><EmployeesTab /></ToastProvider></MemoryRouter></QueryClientProvider>);
  await screen.findByText("لسه مفيش موظفين");
  expect(screen.getAllByRole("button", { name: /موظف جديد/ })).toHaveLength(1);
});
