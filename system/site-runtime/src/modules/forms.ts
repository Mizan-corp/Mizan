/**
 * A visitor's form (`form[data-mz-form]`, `_partials/form.html`), checked as it is filled in and sent
 * without leaving the page.
 *
 * - A field is checked when the visitor leaves it with something in it, and all of them on send; its
 *   problem goes away as soon as it is put right. Each problem sits at its field, tied to it.
 * - On send the first field with a problem gets the focus and a line above the form says so aloud.
 * - What the server refuses is shown the same way. If it can't be reached, every word stays.
 * - Sent: the form gives way to the message that says so (`data-mz-form` names it), which gets the focus.
 *   Other modules hear `form-sent` with `{ id }`.
 * - A WhatsApp link beside the form opens with what the visitor typed (`data-mz-carry`).
 *
 * Without this module the browser checks what it can and the page comes back from the server.
 */
import { closedWords } from '../closed';
import type { Control } from '../fields';
import { problem } from '../fields';
import type { Runtime } from '../runtime';

const FORM = 'form[data-mz-form]';
const SUMMARY = '.mz-form-alert';

const controls = (form: HTMLFormElement): Control[] =>
  [...form.querySelectorAll<Control>('[data-mz-field] :is(input,select,textarea)')];

function say(control: Control, text: string): void {
  const line = control.ownerDocument.getElementById(`${control.id}-error`);
  if (!line) return;
  line.textContent = text;
  line.hidden = !text;
  const about = (control.getAttribute('aria-describedby') ?? '').split(/\s+/).filter((id) => id && id !== line.id);
  if (text) about.push(line.id);
  if (about.length) control.setAttribute('aria-describedby', about.join(' '));
  else control.removeAttribute('aria-describedby');
  if (text) control.setAttribute('aria-invalid', 'true');
  else control.removeAttribute('aria-invalid');
}

/** The controls of which the visitor must fill one (a phone and an email). */
function oneOf(form: HTMLFormElement): Control[] {
  const names = (form.dataset.mzOneOf ?? '').split(' ').filter(Boolean);
  return controls(form).filter((control) => names.includes(control.name));
}

function summary(form: HTMLFormElement, text: string): void {
  const line = form.querySelector<HTMLElement>(SUMMARY);
  if (!line) return;
  // Emptied first: the same words said twice in a row would not be read again.
  line.textContent = '';
  line.hidden = !text;
  line.textContent = text;
}

/** Shows each control's problem; true when there is none. */
function check(form: HTMLFormElement): boolean {
  const found = new Map(controls(form).map((control) => [control, problem(control)]));
  const either = oneOf(form);
  if (either.length && either.every((control) => !control.value.trim())) found.set(either[0], form.dataset.mzOneOfText ?? '');
  return show(form, found);
}

function show(form: HTMLFormElement, found: Map<Control, string>): boolean {
  let first: Control | undefined;
  for (const [control, text] of found) {
    say(control, text);
    if (text) first ??= control;
  }
  summary(form, first ? form.dataset.mzSummary ?? '' : '');
  first?.focus();
  return !first;
}

function busy(form: HTMLFormElement, on: boolean): void {
  const button = form.querySelector<HTMLButtonElement>('button[type=submit]');
  if (on) form.setAttribute('aria-busy', 'true');
  else form.removeAttribute('aria-busy');
  if (!button) return;
  if (on) {
    button.dataset.mzLabel = button.textContent ?? '';
    button.textContent = form.dataset.mzSending ?? button.textContent;
  } else if (button.dataset.mzLabel !== undefined) {
    button.textContent = button.dataset.mzLabel;
    delete button.dataset.mzLabel;
  }
}

async function send(form: HTMLFormElement, runtime: Runtime): Promise<void> {
  const doc = form.ownerDocument;
  const body = new URLSearchParams();
  new FormData(form).forEach((value, name) => { if (typeof value === 'string') body.append(name, value); });
  busy(form, true);
  let failure = form.dataset.mzFailed ?? '';
  try {
    const answer = await fetch(form.action, { method: 'POST', body, headers: { Accept: 'application/json' } });
    if (answer.ok) {
      const done = doc.getElementById(form.dataset.mzForm ?? '');
      if (done) {
        done.hidden = false;
        form.remove();
        done.focus();
      }
      runtime.haptic();
      runtime.emit('form-sent', { id: form.dataset.mzForm });
      return;
    }
    if (answer.status === 422) {
      const { errors } = (await answer.json()) as { errors: Record<string, string> };
      const found = new Map<Control, string>();
      for (const control of controls(form)) {
        const code = errors[control.name];
        const { mzNeeded, mzWrong } = control.dataset;
        const words = code === 'one_of' ? form.dataset.mzOneOfText : code === 'required' ? mzNeeded : mzWrong;
        found.set(control, code ? words || mzNeeded || form.dataset.mzSummary || '' : '');
      }
      if (!show(form, found)) return;
    }
    if (answer.status === 429) failure = form.dataset.mzWait ?? failure;
    failure = (await closedWords(answer, doc)) ?? failure;
  } catch {
    // No connection, or an answer that isn't the form's: the words above say what to do.
  } finally {
    busy(form, false);
  }
  summary(form, failure);
  // The button is under the form, and the line above it: on a phone it can be off the screen.
  form.querySelector(SUMMARY)?.scrollIntoView({ block: 'nearest' });
}

/** A chat link beside a form (`data-mz-carry` names a field) takes along what the visitor typed there. */
function carry(event: Event): void {
  const link = (event.target as Element | null)?.closest?.<HTMLAnchorElement>('a[data-mz-carry]');
  if (!link) return;
  const first = (link.dataset.mzFirst ??= link.href);
  const typed = (link.ownerDocument.getElementById(link.dataset.mzCarry ?? '') as Control | null)?.value.trim();
  link.href = typed ? `${first}${first.includes('text=') ? '%20' : '?text='}${encodeURIComponent(typed)}` : first;
}

export function init(runtime: Runtime): void {
  const doc = runtime.root.ownerDocument;
  const formOf = (event: Event): HTMLFormElement | null => (event.target as Element | null)?.closest?.<HTMLFormElement>(FORM) ?? null;
  // The browser's own bubbles would show instead of the page's words, one field at a time.
  const own = (form: HTMLFormElement) => { form.noValidate = true; };

  const all = () => doc.querySelectorAll<HTMLFormElement>(FORM).forEach(own);
  all();
  runtime.on('page', all);
  // On the way out, whatever opens it: a tap, the keyboard, or a new tab by the middle button.
  for (const way of ['click', 'auxclick']) doc.addEventListener(way, carry);
  doc.addEventListener('focusin', (event) => {
    const form = formOf(event);
    if (form) own(form);
  });
  // A press on a button takes the focus first and lands after: a problem shown in between would push the
  // button away from under it. So a field that was left is looked at once the press is over.
  let held = false;
  const left = new Set<Control>();
  const look = () => setTimeout(() => {
    if (held) return;
    left.forEach((control) => say(control, problem(control)));
    left.clear();
  });
  doc.addEventListener('focusout', (event) => {
    const form = formOf(event);
    const control = event.target as Control;
    // An empty field left behind is not a mistake yet.
    if (form && control.matches('[data-mz-field] *') && control.value?.trim() && control.type !== 'checkbox') { left.add(control); look(); }
  });
  doc.addEventListener('pointerdown', () => { held = true; });
  for (const end of ['pointerup', 'pointercancel']) doc.addEventListener(end, () => { held = false; look(); });
  doc.addEventListener('input', (event) => {
    const form = formOf(event);
    if (!form) return;
    const control = event.target as Control;
    const either = oneOf(form);
    for (const x of either.includes(control) ? either : [control]) {
      if (x.getAttribute('aria-invalid') && !problem(x)) say(x, '');
    }
  });
  doc.addEventListener('submit', (event) => {
    const form = formOf(event);
    // A form with nowhere to post is a preview.
    if (!form || !form.hasAttribute('action')) return;
    event.preventDefault();
    if (form.hasAttribute('aria-busy')) return;
    if (check(form)) void send(form, runtime);
  });
}
