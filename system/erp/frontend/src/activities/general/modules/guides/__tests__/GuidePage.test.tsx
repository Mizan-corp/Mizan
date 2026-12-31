// @vitest-environment jsdom
import { cleanup, configure, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const calls = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn(), postForm: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: calls }));

import { useI18nStore } from "@/i18n";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { arabicShown } from "@app/testing/arabicShown";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import type { Guide, GuideIn, PreviewIn, Site } from "../api";
import GuidePage from "../screens/GuidePage";

configure({ asyncUtilTimeout: 5000 });

const service = { source: "helpdesk.services", id: "s1", kind: "service", name: "تنظيف داخلي", name_en: "Inside cleaning", price: "من 350 ج.م", price_en: "From 350 EGP", photo: null, on_site: true };
const SITE: Site = { languages: ["ar", "en"], sources: [{ id: "helpdesk.services", kind: "service", name: "خدمات", name_en: "Services" }], services_have_button: true };
const GUIDE: Guide = {
  id: "g1", version: 3, title: "اللابتوب بيسخن ليه؟", title_en: "", body: "<p>من التراب.</p>", body_en: "", photo_url: null, published: true,
  changed_at: "2026-12-20T08:00:00Z", published_at: "2026-12-20T08:00:00Z", address: "https://shop.example/guides/x", record: service,
};
let site: Site, guide: Guide;

const Where = () => <p data-testid="where">{useLocation().pathname}</p>;
function mount(id: string, locale: "ar" | "en" = "ar") {
  useI18nStore.setState({ locale });
  document.documentElement.lang = locale;
  renderWithQuery(
    <MemoryRouter initialEntries={[`/c/shop/guides/${id}`]}>
      <Where /><Link to="/c/shop/customers">العملاء</Link>
      <Routes>
        <Route path="/c/shop/guides" element={<p>القايمة</p>} />
        <Route path="/c/shop/guides/:guideId" element={<div data-screen><GuidePage /></div>} />
        <Route path="*" element={<p>شاشة تانية</p>} />
      </Routes>
    </MemoryRouter>,
  );
}
const title = () => screen.findByRole<HTMLTextAreaElement>("textbox", { name: "العنوان" });
const type = async (text: string) => fireEvent.change(await title(), { target: { value: text } });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const sent = (call = calls.put): GuideIn => call.mock.calls.filter(([path]) => path !== "/guides/preview").at(-1)![1];
/** What the preview was last asked to draw. */
const seen = (): PreviewIn | undefined => calls.post.mock.calls.filter(([path]) => path === "/guides/preview").at(-1)?.[1];
/** Too narrow for the preview to stand beside the form. */
const narrow = () => vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }));

beforeEach(() => {
  site = SITE; guide = GUIDE; useAuth.setState({ can: () => false });
  for (const call of Object.values(calls)) call.mockReset();
  calls.get.mockImplementation(async (path: string) =>
    path === "/guides/site" ? site : path === "/guides/records" ? { items: [service, { ...service, id: "s2", name: "تغيير بطارية" }] } : guide);
  const kept = async (_: string, data: GuideIn) => {
    guide = { ...guide, ...data, version: guide.version + 1, record: data.record && service, address: data.published ? GUIDE.address : null } as Guide;
    return guide;
  };
  calls.put.mockImplementation(kept);
  calls.post.mockImplementation((path: string, data: GuideIn) => (path === "/guides/preview" ? Promise.resolve({ html: `<h1>${data.title}</h1>` }) : kept(path, data)));
  calls.del.mockResolvedValue(undefined);
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

describe("how it looks on the website", () => {
  it("is drawn beside the form from what is typed, in the language being written", async () => {
    mount("g1");
    await waitFor(() => expect(seen()).toEqual({
      id: "g1", language: "ar", title: GUIDE.title, title_en: "", body: GUIDE.body, body_en: "", photo_url: null, record: { source: "helpdesk.services", id: "s1" }, published_at: GUIDE.published_at,
    }));
    expect((await screen.findByTitle("شكله على الموقع")).getAttribute("srcdoc")).toBe(`<h1>${GUIDE.title}</h1>`);
    await type("عنوان تاني");
    await waitFor(() => expect(seen()?.title).toBe("عنوان تاني"));
    await waitFor(() => expect([...document.querySelectorAll("iframe")].at(-1)!.getAttribute("srcdoc")).toBe("<h1>عنوان تاني</h1>"));
    press("English");
    await waitFor(() => expect(seen()?.language).toBe("en"));
    expect(calls.put).not.toHaveBeenCalled();
  });

  it("opens from the eye where there is no room beside, and closing goes back to writing", async () => {
    narrow();
    mount("g1");
    await type("عنوان تاني");
    expect(seen()).toBeUndefined();
    press("شوف شكله على الموقع");
    const dialog = await screen.findByRole("dialog", { name: "كده هيبان للزبون" });
    await within(dialog).findByTitle("شكله على الموقع");
    expect(seen()?.title).toBe("عنوان تاني");
    fireEvent.click(within(dialog).getByRole("button", { name: "كمّل كتابة" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((await title()).value).toBe("عنوان تاني");
  });

  it("says so when it can't be drawn, and the form goes on", async () => {
    calls.post.mockRejectedValue(new ApiError(500, "x"));
    mount("g1");
    await screen.findByText("معرفناش نجيب شكله على الموقع.");
    expect(document.querySelector("iframe")).toBeNull();
    calls.post.mockResolvedValue({ html: "<p>تمام</p>" });
    press("جرّب تاني");
    await screen.findByTitle("شكله على الموقع");
    expect((await title()).value).toBe(GUIDE.title);
  });
});

describe("writing a new guide", () => {
  beforeEach(() => { guide = { ...GUIDE, version: 0, title: "", body: "", published: false, published_at: null, address: null, record: null }; });

  it("says what is missing, and pressing publish marks it and goes to the first", async () => {
    mount("new");
    await screen.findByText("ناقص عشان يتنشر: العنوان، والكلام، والخدمة أو المنتج");
    press("انشر");
    expect(await screen.findByText("اكتب العنوان.")).toBeTruthy();
    expect(screen.getByText("الدليل محتاج خدمة أو منتج في آخره عشان يتنشر.")).toBeTruthy();
    await waitFor(() => expect(document.activeElement?.id).toBe("g-title"));
    expect(calls.post.mock.calls.filter(([path]) => path === "/guides")).toEqual([]);
  });

  it("keeps a draft with only a title, then is that guide's own page", async () => {
    mount("new");
    await type("سؤال");
    press("احفظ المسودة");
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/c/shop/guides/g1"));
    expect(sent(calls.post)).toMatchObject({ title: "سؤال", published: false, record: null });
    expect(await screen.findByText("المسودة اتحفظت")).toBeTruthy();
    expect(screen.queryByText("تخرج من غير ما تحفظ؟")).toBeNull();
  });

  it("chooses a service from what is on the website, by name", async () => {
    mount("new");
    await screen.findByText("دليل جديد");
    press("اختار خدمة أو منتج");
    const picker = await screen.findByRole("dialog");
    fireEvent.change(within(picker).getByRole("searchbox"), { target: { value: "تنظ" } });
    await waitFor(() => expect(calls.get).toHaveBeenCalledWith("/guides/records", { source: "helpdesk.services", q: "تنظ" }));
    fireEvent.click(await within(picker).findByRole("button", { name: /تنظيف داخلي/ }));
    expect(await screen.findByText("خدمة · من 350 ج.م")).toBeTruthy();
    expect(screen.getByText("ناقص عشان يتنشر: العنوان، والكلام")).toBeTruthy();
  });

  it("says before and after choosing that a service will have no button, with the way to add a number", async () => {
    const line = /^موقعك مفيهوش نموذج طلب ولا واتساب ولا تليفون، فالخدمة هتظهر من غير زرار\./, promise = /وزرار الطلب/;
    site = { ...SITE, services_have_button: false };
    useAuth.setState({ can: (perm: string) => perm === "settings" });
    mount("new");
    expect(await screen.findByText(line)).toBeTruthy();
    expect(screen.queryByText(promise)).toBeNull();
    expect(screen.getByRole("link", { name: "ضيف رقمك" }).getAttribute("href")).toBe("/c/shop/settings/shop?at=settings.whatsapp");
    press("اختار خدمة أو منتج");
    fireEvent.click(await within(await screen.findByRole("dialog")).findByRole("button", { name: /تنظيف داخلي/ }));
    expect(await screen.findByText("خدمة · من 350 ج.م")).toBeTruthy();
    expect(screen.getByText(line)).toBeTruthy();
  });

  it("has no way there for whoever can't open the settings, and says nothing of a product", async () => {
    site = { ...SITE, services_have_button: false };
    mount("g1");
    expect(await screen.findByText(/^موقعك مفيهوش نموذج طلب/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "ضيف رقمك" })).toBeNull();
    cleanup();
    guide = { ...GUIDE, record: { ...service, source: "inventory.products", kind: "product" } };
    mount("g1");
    expect(await screen.findByText("منتج · من 350 ج.م")).toBeTruthy();
    expect(screen.queryByText(/^موقعك مفيهوش نموذج طلب/)).toBeNull();
  });

  it("asks a shop with nothing to lead to for a title and a text only", async () => {
    site = { languages: ["ar"], sources: [], services_have_button: true };
    mount("new");
    await screen.findByText("ناقص عشان يتنشر: العنوان، والكلام");
    expect(screen.queryByText("في آخر الدليل")).toBeNull();
    expect(screen.queryByRole("group", { name: "لغة الكلام" })).toBeNull(); // a website in one language
  });
});

describe("a guide on the website", () => {
  it("has no bar until something changes, then says the website changes with it", async () => {
    mount("g1");
    await title();
    expect(screen.queryByRole("button", { name: "احفظ" })).toBeNull();
    await type("عنوان جديد");
    expect(screen.getByText("لما تحفظه بيظهر على الموقع على طول.")).toBeTruthy();
    press("احفظ");
    await screen.findByText("اتحفظ، والموقع اتحدّث");
    expect(sent()).toMatchObject({ title: "عنوان جديد", published: true, version: 3, record: { source: "helpdesk.services", id: "s1" } });
    await type("وتاني");
    press("احفظ");
    await waitFor(() => expect(sent()).toMatchObject({ title: "وتاني", version: 4 }));
  });

  it("comes off the website and stays as a draft, which can go back", async () => {
    mount("g1");
    await title();
    press("شيله");
    await screen.findByText("اتشال من الموقع وبقى مسودة");
    expect(sent()).toMatchObject({ published: false });
    press("انشر");
    await screen.findByText("اتنشر على الموقع");
    expect(screen.getByRole("link", { name: "افتحه" }).getAttribute("href")).toBe(GUIDE.address);
  });

  it("is written in both languages, each kept with its own", async () => {
    mount("g1");
    await title();
    press("English");
    await type("Why is it hot?");
    expect(screen.getByText("كمّل العنوان والكلام عشان يظهر في موقعك الإنجليزي.")).toBeTruthy();
    press("العربي");
    expect((await title()).value).toBe(GUIDE.title);
    press("احفظ");
    await waitFor(() => expect(sent()).toMatchObject({ title: GUIDE.title, title_en: "Why is it hot?" }));
  });

  it("says when what it leads to left the website, and keeps it", async () => {
    guide = { ...GUIDE, record: { ...service, name: "", name_en: "", price: null, on_site: false } };
    mount("g1");
    expect(await screen.findByText(/الخدمة دي مش على الموقع دلوقتي/)).toBeTruthy();
    await type("تعديل");
    press("احفظ");
    await waitFor(() => expect(sent().record).toEqual({ source: "helpdesk.services", id: "s1" }));
  });
});

describe("what was typed isn't lost", () => {
  it("stays after a save that failed, which can be tried again", async () => {
    calls.put.mockRejectedValueOnce(new ApiError(0, "Failed to fetch"));
    mount("g1");
    await type("كلام مهم");
    press("احفظ");
    await screen.findByText("متحفظش");
    expect((await title()).value).toBe("كلام مهم");
    press("جرّب تاني");
    await screen.findByText("اتحفظ، والموقع اتحدّث");
  });

  const changed = () => new ApiError(409, "حد حفظ الدليل ده بعد ما فتحته", { detail: { message: "حد حفظ الدليل ده بعد ما فتحته", version: 7, changed_by: "منى", changed_at: "2026-12-20T13:00:00Z" } });

  it("says who saved first in English too, with the name marked as Arabic", async () => {
    calls.put.mockRejectedValueOnce(changed());
    mount("g1", "en");
    fireEvent.change(await screen.findByLabelText("Title"), { target: { value: "Mine" } });
    press("Save");
    const said = await screen.findByRole("alertdialog");
    expect(said.textContent!.replace(/[\u2066-\u2069]/g, "")).toMatch(/20.*, منى saved another version\. What you wrote is still here/);
    expect(said.querySelector("bdi")!.lang).toBe("ar");
  });

  it("stays when someone else saved first: it says who and when, and saves over theirs only when told", async () => {
    calls.put.mockRejectedValueOnce(changed());
    mount("g1");
    await type("كلامي أنا");
    press("احفظ");
    const said = await screen.findByRole("alertdialog");
    expect(said.textContent!.replace(/[\u2066-\u2069]/g, "")).toMatch(/فيه نسخة تانية اتحفظت 20 ديسمبر.* باسم منى\. اللي كتبته لسه هنا ومتحفظش/);
    expect((document.getElementById("g-title") as HTMLTextAreaElement).value).toBe("كلامي أنا");
    fireEvent.click(within(said).getByRole("button", { name: "احفظ بتاعتي" }));
    await screen.findByText("اتحفظ، والموقع اتحدّث");
    expect(sent()).toMatchObject({ title: "كلامي أنا", version: 7 });
  });

  it("gives way to the new version when that is what the person opens", async () => {
    calls.put.mockRejectedValueOnce(changed());
    mount("g1");
    await type("كلامي أنا");
    press("احفظ");
    guide = { ...GUIDE, title: "كلام منى", version: 7 };
    fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "افتح النسخة الجديدة" }));
    await waitFor(async () => expect((await title()).value).toBe("كلام منى"));
    await type("كلام منى وأنا");
    press("احفظ");
    await waitFor(() => expect(sent()).toMatchObject({ version: 7 }));
  });

  it("stays when the new version can't be opened", async () => {
    calls.put.mockRejectedValueOnce(changed());
    mount("g1");
    await type("كلامي أنا");
    press("احفظ");
    const said = await screen.findByRole("alertdialog");
    calls.get.mockRejectedValue(new ApiError(0, "Failed to fetch"));
    fireEvent.click(within(said).getByRole("button", { name: "افتح النسخة الجديدة" }));
    await screen.findByText("معرفناش نفتح النسخة الجديدة");
    expect((await title()).value).toBe("كلامي أنا");
  });

  it("isn't called a change when the text is only visited", async () => {
    guide = { ...GUIDE, body: '<p>من <a href="https://a.example/?x=1&amp;y=2" rel="noopener noreferrer">التراب</a>&nbsp;كله.</p>' };
    mount("g1");
    await title();
    const body = document.getElementById("g-body")!;
    fireEvent.focus(body);
    fireEvent.blur(body);
    expect(screen.queryByText("فيه تعديل متحفظش")).toBeNull();
    body.innerHTML = "<p>كلام تاني</p>";
    fireEvent.input(body);
    expect(screen.getByText("فيه تعديل متحفظش")).toBeTruthy();
    body.innerHTML = "";
    fireEvent.input(body);
    expect(screen.getByText("ناقص: الكلام.")).toBeTruthy();
  });

  it("doesn't offer to cover theirs when nothing was typed", async () => {
    calls.put.mockRejectedValueOnce(changed());
    mount("g1");
    await title();
    press("شيله");
    const said = await screen.findByRole("alertdialog");
    expect(within(said).getAllByRole("button").map((b) => b.textContent)).toEqual(["افتح النسخة الجديدة"]);
  });

  it("is asked about before leaving, and can be saved on the way out", async () => {
    mount("g1");
    await type("لسه بكتب");
    fireEvent.click(screen.getByRole("link", { name: "العملاء" }));
    const asked = await screen.findByRole("alertdialog");
    expect(screen.getByTestId("where").textContent).toBe("/c/shop/guides/g1");
    fireEvent.click(within(asked).getByRole("button", { name: "احفظ واخرج" }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/c/shop/customers"));
    expect(sent().title).toBe("لسه بكتب");
  });
});

describe("a photo and a draft's end", () => {
  it("sends the photo when it is chosen, and says why another can't be", async () => {
    calls.postForm.mockResolvedValue({ url: "/uploads/p.webp" });
    mount("g1");
    await title();
    const input = document.querySelector<HTMLInputElement>("input[type=file]")!;
    fireEvent.change(input, { target: { files: [new File(["x"], "a.pdf", { type: "application/pdf" })] } });
    expect(await screen.findByText("الصورة لازم تكون JPG أو PNG أو WebP")).toBeTruthy();
    fireEvent.change(input, { target: { files: [new File(["x"], "a.png", { type: "image/png" })] } });
    await screen.findByRole("button", { name: "غيّرها" });
    press("احفظ");
    await waitFor(() => expect(sent().photo_url).toBe("/uploads/p.webp"));
  });

  it("asks before a draft is deleted, then goes to the list", async () => {
    guide = { ...GUIDE, published: false, address: null };
    mount("g1");
    await title();
    press("امسحه");
    fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "امسحه خالص" }));
    await screen.findByText("القايمة");
    expect(calls.del).toHaveBeenCalledWith("/guides/g1?version=3");
  });

  it("says so when the guide isn't there", async () => {
    calls.get.mockImplementation(async (path: string) => { if (path === "/guides/site") return site; throw new ApiError(404, "الدليل ده مش موجود"); });
    mount("g1");
    await screen.findByText("الدليل ده مش موجود");
  });
});

it("is in English for an English user, beside the Arabic text it is about", async () => {
  mount("g1", "en");
  await screen.findByRole("textbox", { name: "Title" });
  for (const said of ["Edit guide", "Photo", "Text", "At the end of the guide", "Service · From 350 EGP", "Take it off the website",
    "English is optional. Without it, the guide won't show on your English site."]) expect(screen.getByText(said), said).toBeTruthy();
  expect(arabicShown(document.querySelector("[data-screen]")!)).toEqual([]);
  fireEvent.change(screen.getByRole("textbox", { name: "Title" }), { target: { value: "" } });
  expect(screen.getByText("Still missing: a title.")).toBeTruthy();
});
