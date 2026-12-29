/** Why a chosen file isn't taken when the browser can't open it as a picture, in the server's own words. */
export const NOT_A_PICTURE = "الملف ده مش صورة، حتى لو اسمه كده. اختار صورة بتفتح عندك: JPEG أو PNG أو GIF أو WebP.";

/** Whether the browser opens this file as a picture. Its type comes from its name: a text file renamed .jpg says
 *  "image/jpeg" too. A browser that can't tell says yes; the server reads the file itself. */
export async function opensAsPicture(file: File): Promise<boolean> {
  if (typeof createImageBitmap !== "function") return true;
  try {
    (await createImageBitmap(file)).close();
    return true;
  } catch {
    return false;
  }
}
