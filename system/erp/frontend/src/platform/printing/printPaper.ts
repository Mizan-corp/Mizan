/** Hands one paper to the browser's printing, and says how long that took. The page's own script stands still while a print window is open. */
export function printPaper(html: string): Promise<number> {
  return new Promise((done) => {
    document.getElementById("paper")?.remove();
    const frame = document.createElement("iframe");
    frame.id = "paper";
    frame.title = "";
    frame.tabIndex = -1;
    frame.setAttribute("aria-hidden", "true");
    frame.style.cssText = "position:fixed;top:0;inset-inline-start:-200vw;width:80mm;height:10px;border:0";
    frame.srcdoc = html;
    frame.onload = async () => {
      const paper = frame.contentWindow!;
      await paper.document.fonts?.ready;
      const began = performance.now();
      const finish = () => { clearTimeout(unsaid); done(performance.now() - began); };
      // Safari goes on without waiting for its window, and may never say that it closed.
      const unsaid = setTimeout(finish, 60_000);
      paper.addEventListener("afterprint", finish, { once: true });
      paper.focus();
      paper.print();
    };
    document.body.append(frame);
  });
}
