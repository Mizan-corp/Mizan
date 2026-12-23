/**
 * «فورم التواصل مفيهوش خانة موبايل: ضيفها؟» (owner trial, round 6). Contact forms made before
 * #439 ask only for a name, an email and a message, so the owner can't answer them on WhatsApp.
 * The publish dialog names such a form and turns its optional phone field on: an ordinary edit
 * the owner sees on the canvas, saves and can undo. The same rule as the Simple Studio's
 * checklist (simple/contact_phone.py): a one-line request band (layout inline) is not a contact
 * form, and the public form reads the desktop setting, so a device override hiding it is dropped.
 */
import type {PageNode} from './pagetree';
import {editNativeTree, nativeNodes} from './nativeTree';

const isContactForm = (n: PageNode) => n.type === 'form' && n.settings?.desktop?.layout !== 'inline';

/** The contact forms in the tree that don't ask for a phone. */
export function formsWithoutPhone(tree: PageNode | null | undefined): string[] {
  if (!tree) return [];
  return nativeNodes(tree).filter(n => isContactForm(n) && !n.settings?.desktop?.field_phone).map(n => n.id);
}

/** The tree with the phone field on in every contact form. */
export function withContactPhone(tree: PageNode): PageNode {
  let next = tree;
  for (const id of formsWithoutPhone(tree)) {
    next = editNativeTree(next, {kind: 'setting', id, device: 'desktop', field: 'field_phone', value: true});
    const node = nativeNodes(next).find(n => n.id === id)!;
    for (const device of ['tablet', 'mobile'] as const) {
      if (node.settings?.[device] && 'field_phone' in node.settings[device]) {
        next = editNativeTree(next, {kind: 'setting', id, device, field: 'field_phone', value: null});
      }
    }
  }
  return next;
}
