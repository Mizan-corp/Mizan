/** The studio's notice bar: what the owner reads after an edit is refused.
 *
 * The app chrome hides routine notices (studio.css:
 * `.mz-editor .studio-notice.routine-notice{display:none}`), so anything the owner has to act
 * on has to be marked important explicitly. The English keyword test below only serves old call
 * sites that pass English text; it cannot recognise a refusal written in Arabic, which is why a
 * refusal never depends on it.
 */
export type NoticeLevel = 'routine' | 'important';

const ENGLISH_REFUSAL = /failed|refused|Newer|unverified/i;

export function noticeClass(text: string, level: NoticeLevel = 'routine'): string {
  const important = level === 'important' || ENGLISH_REFUSAL.test(text);
  return `studio-notice ${important ? 'important-notice' : 'routine-notice'}`;
}

/** A refused edit as the notice bar shows it: the tree's own message when it threw one,
 * otherwise the caller's fallback, and always visible whatever language the message is in. */
export function refusalNotice(error: unknown, fallback: string): { text: string; level: NoticeLevel } {
  const text = error instanceof Error && error.message ? error.message : fallback;
  return { text, level: 'important' };
}
