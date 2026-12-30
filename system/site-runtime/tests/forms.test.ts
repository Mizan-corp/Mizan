import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { events } from '../src/core';
import { digits, isMobile } from '../src/fields';
import { init } from '../src/modules/forms';

const EGYPT = { cc: '20', trunk: '0', length: 10, starts: ['10', '11', '12', '15'] };

describe('the phone rule', () => {
  it('takes one mobile number however it is written', () => {
    for (const raw of ['01012345678', '010 1234 5678', '+201012345678', '00201012345678', '1012345678', '٠١٠١٢٣٤٥٦٧٨', '۰۱۰۱۲۳۴۵۶۷۸']) {
      expect(isMobile(raw, EGYPT), raw).toBe(true);
    }
  });
  it('refuses what the server refuses', () => {
    for (const raw of ['', '0123', '0623334444', '01312345678', '+14155550100', '010123456789']) expect(isMobile(raw, EGYPT), raw).toBe(false);
  });
  it('reads Arabic digits', () => {
    expect(digits('٠١٠-٢ ۳')).toBe('01023');
  });
});

const field = (name: string, control: string) => `<div data-mz-field>${control.replace(/^<(\w+)/, `<$1 id="f-${name}" name="${name}"`)}
  <p id="f-${name}-error" hidden></p></div>`;

const said: unknown[] = [];
let stop: AbortController;
const form = () => document.querySelector('form')!;
const control = (name: string) => document.getElementById(`f-${name}`) as HTMLInputElement;
const error = (name: string) => document.getElementById(`f-${name}-error`)!;
const alertLine = () => document.querySelector<HTMLElement>('.mz-form-alert')!;

function type(name: string, value: string) {
  control(name).value = value;
  control(name).dispatchEvent(new Event('input', { bubbles: true }));
}
function leave(name: string) {
  control(name).dispatchEvent(new FocusEvent('focusout', { bubbles: true }));
}
function submit() {
  const event = new SubmitEvent('submit', { bubbles: true, cancelable: true });
  form().dispatchEvent(event);
  return event;
}
function answer(status: number, body: unknown = {}) {
  const fetched = vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } }));
  vi.stubGlobal('fetch', fetched);
  return fetched;
}
const settle = () => new Promise((done) => setTimeout(done, 0));

const shown = vi.fn();

beforeEach(() => {
  said.length = 0;
  shown.mockClear();
  Element.prototype.scrollIntoView = function () { shown(this); }; // jsdom has none
  stop = new AbortController();
  // Each test starts the module again: its listeners go with the test.
  const add = document.addEventListener.bind(document);
  vi.spyOn(document, 'addEventListener').mockImplementation((name: string, run: EventListenerOrEventListenerObject) =>
    add(name, run, { signal: stop.signal }));
  document.body.innerHTML = `<div id="s-sent" hidden tabindex="-1">Thanks</div>
    <form action="/forms/shop/contact/s_1?lang=en" data-mz-form="s-sent" data-mz-one-of="phone email" data-mz-one-of-text="Phone or email"
      data-mz-summary="Check the fields" data-mz-sending="Sending" data-mz-failed="Not sent" data-mz-wait="Wait a minute">
      <p class="mz-form-alert" role="alert" hidden></p>
      ${field('name', '<input required data-mz-needed="Enter your name">')}
      ${field('phone', `<input aria-describedby="reach" data-mz-wrong="Not a mobile" data-mz-phone='${JSON.stringify(EGYPT)}'>`)}
      ${field('email', '<input type="email" aria-describedby="reach" data-mz-wrong="Not an email">')}
      ${field('agree', '<input type="checkbox" value="yes" required data-mz-needed="Tick to agree">')}
      <input name="website"><button type="submit">Send</button></form>`;
  init({ root: document.documentElement, ...events(document), haptic: () => {} });
  events(document).on('form-sent', (detail) => said.push(detail));
});

afterEach(() => {
  stop.abort();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('the WhatsApp link beside it', () => {
  const open = (href: string, way = 'click') => {
    let link = document.querySelector<HTMLAnchorElement>('a');
    if (!link) {
      document.body.insertAdjacentHTML('beforeend', `<a data-mz-carry="f-name" href="${href}"><b>Ask</b></a>`);
      link = document.querySelector('a')!;
      link.addEventListener('click', (event) => event.preventDefault());
    }
    link.firstElementChild!.dispatchEvent(new MouseEvent(way, { bubbles: true, cancelable: true }));
    return link.href;
  };
  it('opens with what was typed, once, however often it is opened', () => {
    expect(open('https://wa.me/2010?text=I%20want%3A')).toBe('https://wa.me/2010?text=I%20want%3A');
    type('name', ' رام 8 & more ');
    const full = `https://wa.me/2010?text=I%20want%3A%20${encodeURIComponent('رام 8 & more')}`;
    expect(open('', 'auxclick')).toBe(full);
    expect(open('')).toBe(full);
    type('name', '');
    expect(open('')).toBe('https://wa.me/2010?text=I%20want%3A');
  });
  it('starts a message where the shop has none', () => {
    type('name', 'SSD');
    expect(open('https://wa.me/2010')).toBe('https://wa.me/2010?text=SSD');
  });
});

describe('while it is filled in', () => {
  it('shows the page’s own words instead of the browser’s bubbles', () => {
    expect(form().noValidate).toBe(true);
  });
  it('checks a field once it is left with something in it, and ties the problem to it', async () => {
    leave('phone');
    await settle();
    expect(error('phone').hidden).toBe(true);
    type('phone', '0123');
    expect(error('phone').hidden).toBe(true);
    leave('phone');
    await settle();
    expect(error('phone').textContent).toBe('Not a mobile');
    expect(control('phone').getAttribute('aria-invalid')).toBe('true');
    expect(control('phone').getAttribute('aria-describedby')).toBe('reach f-phone-error');
  });
  it('leaves the page still while a button is being pressed, so the press lands', async () => {
    const pointer = (name: string) => document.dispatchEvent(new Event(name));
    type('phone', '0123');
    pointer('pointerdown');
    leave('phone');
    await settle();
    expect(error('phone').hidden).toBe(true);
    pointer('pointerup');
    expect(error('phone').hidden).toBe(true); // the click comes after this, in the same turn
    await settle();
    expect(error('phone').hidden).toBe(false);
  });
  it('clears the problem as soon as it is put right', async () => {
    type('email', 'someone');
    leave('email');
    await settle();
    expect(error('email').hidden).toBe(false);
    type('email', 'someone@example.com');
    expect(error('email').hidden).toBe(true);
    expect(control('email').hasAttribute('aria-invalid')).toBe(false);
    expect(control('email').getAttribute('aria-describedby')).toBe('reach');
  });
});

describe('on send', () => {
  it('sends nothing while a field is wrong: it says so, and goes to the first one', () => {
    const fetched = answer(200);
    expect(submit().defaultPrevented).toBe(true);
    expect(fetched).not.toHaveBeenCalled();
    expect([error('name'), error('phone'), error('agree')].map((e) => e.textContent)).toEqual(['Enter your name', 'Phone or email', 'Tick to agree']);
    expect(error('email').hidden).toBe(true);
    expect(alertLine().textContent).toBe('Check the fields');
    expect(document.activeElement).toBe(control('name'));
  });
  it('one of the phone and the email is enough, and either clears the problem', () => {
    submit();
    type('email', 'someone@example.com');
    expect(error('phone').hidden).toBe(true);
  });

  function fill() {
    type('name', 'Mona');
    type('phone', '01012345678');
    control('agree').checked = true;
  }

  it('gives way to the message that it was sent', async () => {
    const fetched = answer(200, { sent: true });
    fill();
    submit();
    expect(form().getAttribute('aria-busy')).toBe('true');
    expect(form().querySelector('button')!.textContent).toBe('Sending');
    submit();
    await settle();
    expect(fetched).toHaveBeenCalledTimes(1);
    const [url, init_] = fetched.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain('/forms/shop/contact/s_1?lang=en');
    expect(String(init_.body)).toBe('name=Mona&phone=01012345678&email=&agree=yes&website=');
    expect(document.querySelector('form')).toBeNull();
    expect(document.getElementById('s-sent')!.hidden).toBe(false);
    expect(document.activeElement!.id).toBe('s-sent');
    expect(said).toEqual([{ id: 's-sent' }]);
  });
  it('shows what the server refused at its field', async () => {
    answer(422, { errors: { phone: 'invalid' } });
    fill();
    submit();
    await settle();
    expect(error('phone').textContent).toBe('Not a mobile');
    expect(document.activeElement).toBe(control('phone'));
    expect(form().querySelector('button')!.textContent).toBe('Send');
  });
  it('keeps every word when it cannot be sent', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('offline'); }));
    fill();
    submit();
    await settle();
    expect(alertLine().textContent).toBe('Not sent');
    expect(control('name').value).toBe('Mona');
    expect(form().hasAttribute('aria-busy')).toBe(false);
    expect(shown).toHaveBeenCalledExactlyOnceWith(alertLine());
  });
  it('says to wait when there were too many', async () => {
    answer(429);
    fill();
    submit();
    await settle();
    expect(alertLine().textContent).toBe('Wait a minute');
  });
  it('leaves a preview, which has nowhere to post, alone', () => {
    form().removeAttribute('action');
    const fetched = answer(200);
    expect(submit().defaultPrevented).toBe(false);
    expect(fetched).not.toHaveBeenCalled();
  });
});

it('checks the forms of the next page too', () => {
  document.body.insertAdjacentHTML('beforeend', '<form id="next" data-mz-form="next-sent"></form>');
  const next = document.querySelector<HTMLFormElement>('#next')!;
  expect(next.noValidate).toBe(false);
  document.dispatchEvent(new CustomEvent('mz:page'));
  expect(next.noValidate).toBe(true);
});
