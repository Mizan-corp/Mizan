// @vitest-environment jsdom
// A second workspace: it asks how the owner works only for an activity that has more than one way, as sign-up does.
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const { create } = vi.hoisted(() => ({ create: vi.fn(() => new Promise(() => undefined)) }));
vi.mock("@app/lib/data", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@app/lib/data")>()),
  useWorkspaces: () => ({ isPending: false, isError: false, data: { items: [], offered: ["retail", "pharmacy"],
    sizes: { pharmacy: [{ id: "one", name: "صيدلية واحدة", name_en: "One pharmacy" }, { id: "chain", name: "سلسلة", name_en: "A chain" }] } } }),
  useMe: () => ({ data: { id: "o1", email_verified: true } }),
  useAction: () => ({ mutateAsync: create, isPending: false }),
}));
vi.mock("@app/lib/open", () => ({ useOpenWorkspace: () => ({ open: vi.fn(), opening: null }) }));
import Workspaces from "./Workspaces";

afterEach(cleanup);

it("asks how you work where the activity has more than one way, with the first one picked", async () => {
  render(<MemoryRouter><Workspaces /></MemoryRouter>);
  fireEvent.click(screen.getAllByRole("button", { name: /مساحة/ })[0]);
  fireEvent.change(await screen.findByLabelText("اسم المنشأة"), { target: { value: "صيدلية النور" } });
  expect(screen.queryByLabelText("شغلك شكله إيه؟")).toBeNull();
  fireEvent.change(screen.getByLabelText("النشاط"), { target: { value: "pharmacy" } });
  expect((screen.getByLabelText("شغلك شكله إيه؟") as HTMLSelectElement).value).toBe("one");
  fireEvent.change(screen.getByLabelText("شغلك شكله إيه؟"), { target: { value: "chain" } });
  fireEvent.submit(screen.getByLabelText("النشاط").closest("form")!);
  await waitFor(() => expect(create).toHaveBeenCalledWith(expect.objectContaining({ sector: "pharmacy", size: "chain" })));
});
