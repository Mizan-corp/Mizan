// @vitest-environment jsdom
// The product form's picture field. A picture reaches the website only through the product's
// upload route (it records the workspace's product_image file the card checks), so the form has to
// offer that upload, show what is stored, and refuse a file the server would refuse.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const postForm = vi.fn();
vi.mock("@/lib/api", () => ({
  api: { postForm: (...args: unknown[]) => postForm(...args) },
  apiUrl: (path: string) => `https://api.test${path}`,
}));
vi.mock("@/components/ui", () => ({
  Button: ({ children, variant: _v, size: _s, ...rest }: any) => <button {...rest}>{children}</button>,
}));

import { ProductPictureField, pictureProblem, uploadProductImage } from "../ProductPicture";

beforeEach(() => {
  postForm.mockReset();
  URL.createObjectURL = vi.fn(() => "blob:chosen");
  URL.revokeObjectURL = vi.fn();
});
afterEach(cleanup);

const png = (size = 10, type = "image/png", name = "mouse.png") => new File([new Uint8Array(size)], name, { type });
const choose = (file: File) => fireEvent.change(screen.getByTestId("product-picture-input"), { target: { files: [file] } });

describe("the product picture field", () => {
  it("offers an upload when the product has no picture", () => {
    render(<ProductPictureField id="f" current={null} file={null} onFile={() => {}} name="ماوس" />);
    expect(screen.getByRole("button", { name: /رفع صورة/ })).toBeTruthy();
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("shows the stored picture and offers to change it", () => {
    render(<ProductPictureField id="f" current="/uploads/t/x/product_image/p.png" file={null} onFile={() => {}} name="ماوس" />);
    expect((screen.getByRole("img") as HTMLImageElement).src).toBe("https://api.test/uploads/t/x/product_image/p.png");
    expect(screen.getByRole("button", { name: /تغيير الصورة/ })).toBeTruthy();
  });

  it("hands a chosen image to the form and previews it", () => {
    const onFile = vi.fn();
    const { rerender } = render(<ProductPictureField id="f" current={null} file={null} onFile={onFile} name="ماوس" />);
    const file = png();
    choose(file);
    expect(onFile).toHaveBeenCalledWith(file);
    rerender(<ProductPictureField id="f" current={null} file={file} onFile={onFile} name="ماوس" />);
    expect((screen.getByRole("img") as HTMLImageElement).src).toBe("blob:chosen");
    fireEvent.click(screen.getByRole("button", { name: /إلغاء الاختيار/ }));
    expect(onFile).toHaveBeenLastCalledWith(null);
  });

  it("refuses a file the server would refuse, before the save", () => {
    const onFile = vi.fn();
    render(<ProductPictureField id="f" current={null} file={null} onFile={onFile} name="ماوس" />);
    choose(png(10, "image/heic", "IMG_1.HEIC"));
    expect(onFile).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("نوع الملف غير مدعوم");
    choose(png(5 * 1024 * 1024 + 1));
    expect(onFile).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("5 ميجابايت");
  });

  it("takes back a file the browser can't open as a picture, whatever its name says", async () => {
    vi.stubGlobal("createImageBitmap", vi.fn((f: File) => (f.name === "note.jpg" ? Promise.reject(new Error("not an image")) : Promise.resolve({ close: () => {} }))));
    const onFile = vi.fn();
    render(<ProductPictureField id="f" current={null} file={null} onFile={onFile} name="ماوس" />);
    choose(png(10, "image/jpeg", "note.jpg"));
    expect((await screen.findByRole("alert")).textContent).toContain("الملف ده مش صورة");
    expect(onFile).toHaveBeenLastCalledWith(null);
    const file = png();
    choose(file);
    await waitFor(() => expect(createImageBitmap).toHaveBeenCalledTimes(2));
    expect(onFile).toHaveBeenLastCalledWith(file);
    expect(screen.queryByRole("alert")).toBeNull();
    vi.unstubAllGlobals();
  });
});

describe("the product picture upload", () => {
  it("accepts the four types the server accepts, up to 5 MB", () => {
    for (const type of ["image/jpeg", "image/png", "image/gif", "image/webp"]) expect(pictureProblem(png(10, type))).toBeNull();
    expect(pictureProblem(png(5 * 1024 * 1024))).toBeNull();
  });

  it("posts the file to the product's own image route", async () => {
    postForm.mockResolvedValue({ image_url: "/uploads/t/x/product_image/p.png" });
    const file = png();
    await uploadProductImage("p1", file);
    const [path, form] = postForm.mock.calls[0] as [string, FormData];
    expect(path).toBe("/products/p1/image");
    expect(form.get("file")).toBe(file);
  });
});
