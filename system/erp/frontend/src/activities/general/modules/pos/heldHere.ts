// What the till keeps in the browser's storage besides the sales waiting to be sent: bills on hold
// (PosPage) and the open cart (openCart). lib/movedAddress asks before the app leaves an address.
const HELD = ["mizan.held_bills", "vendora.held_bills"];
const OPEN_CART = "mizan.open_cart|";

export function tillHoldsBills(): boolean {
  const held = HELD.some((key) => { const bills = localStorage.getItem(key); return !!bills && bills !== "[]"; });
  return held || [localStorage, sessionStorage].some((s) => Object.keys(s).some((k) => k.startsWith(OPEN_CART)));
}
