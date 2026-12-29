/**
 * Puts what another page's server HTML says on elements that stay: the header, the bars, the footer and the drawers keep
 * their nodes, so nothing in them blinks, scrolls back or loads again, and only what differs changes (the lit tab, a title).
 */

/** Attributes the runtime writes on these parts itself; the server's HTML says nothing about them. */
const OWN = /^(role|open|data-open|data-mz-as|aria-(expanded|controls|haspopup|busy))$/;
/** Messages on screen stay through a navigation. */
const LEAVE = '[data-mz-type="toasts"]';

const element = (node: Node): node is Element => node.nodeType === 1;

/** The children of `now` as those of `next`: by id where they have one, else by their place. */
function children(now: Element, next: Element, keep: string): void {
  const from = [...now.childNodes];
  const to = [...next.childNodes];
  const alike = (a: Node, b: Node) => a.nodeName === b.nodeName && (!element(a) || a.id === (b as Element).id);
  if (from.length === to.length && from.every((node, i) => alike(node, to[i]!))) {
    from.forEach((node, i) => {
      const other = to[i]!;
      if (element(node)) morph(node, other as Element, keep);
      else if (node.nodeValue !== other.nodeValue) node.nodeValue = other.nodeValue;
    });
    return;
  }
  const byId = new Map(from.filter(element).filter((el) => el.id).map((el) => [el.id, el]));
  now.replaceChildren(...to.map((other) => {
    const mine = element(other) ? byId.get(other.id) : undefined;
    if (!mine || !alike(mine, other)) return now.ownerDocument.importNode(other, true);
    morph(mine, other as Element, keep);
    return mine;
  }));
}

/** `keep`: a selector of what is newer on the page than in `next`. */
export function morph(now: Element, next: Element, keep = ''): void {
  if (now.isEqualNode(next) || now.matches(LEAVE) || (keep && now.matches(keep))) return;
  for (const { name } of [...now.attributes]) if (!next.hasAttribute(name) && !OWN.test(name)) now.removeAttribute(name);
  for (const { name, value } of [...next.attributes]) if (!OWN.test(name) && now.getAttribute(name) !== value) now.setAttribute(name, value);
  children(now, next, keep);
}
