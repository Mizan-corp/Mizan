/**
 * Resolves when the element's own transitions have ended. A transition that never reports its end
 * holds nobody up for longer than `most` ms.
 */
export function settled(el: Element, win: Window, most = 900): Promise<void> {
  const running = typeof el.getAnimations === 'function' ? el.getAnimations() : [];
  if (!running.length) return Promise.resolve();
  return Promise.race([
    Promise.allSettled(running.map((animation) => animation.finished)).then(() => undefined),
    new Promise<void>((resolve) => { win.setTimeout(resolve, most); }),
  ]);
}
