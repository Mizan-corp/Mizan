import { type RefObject, useLayoutEffect, useRef } from "react";

const CHOSEN = '[aria-selected="true"], [aria-current="page"], [aria-pressed="true"]';

/** For a row that scrolls sideways (tabs, filters): its edge fades on the side where more follows, and not at
 *  that side's end (`data-more` in styles.css), and it starts with the chosen one in sight. `chosen`: what is
 *  open now, so that it is brought into sight again when it changes. */
export function useScrollRow<T extends HTMLElement>(chosen?: string): RefObject<T | null> {
  const row = useRef<T>(null);
  useLayoutEffect(() => {
    row.current?.querySelector(CHOSEN)?.scrollIntoView?.({ block: "nearest", inline: "center" });
  }, [chosen]);
  // After every render: a tab may have come or gone with a permission.
  useLayoutEffect(() => {
    const el = row.current;
    if (!el) return;
    const measure = () => {
      const { left, right } = hidden(el);
      const more = [left && "left", right && "right"].filter(Boolean).join(" ");
      if (more) el.dataset.more = more; else delete el.dataset.more;
    };
    measure();
    el.addEventListener("scroll", measure, { passive: true });
    const sizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    for (const x of [el, ...el.children]) sizes?.observe(x);
    return () => { el.removeEventListener("scroll", measure); sizes?.disconnect(); };
  });
  return row;
}

/** Which sides have something out of sight. From right to left, scrollLeft goes from 0 down. */
export function hidden(el: Pick<HTMLElement, "scrollLeft" | "scrollWidth" | "clientWidth">, rtl = getComputedStyle(el as HTMLElement).direction === "rtl") {
  const over = el.scrollWidth - el.clientWidth;
  const fromLeft = rtl ? over + el.scrollLeft : el.scrollLeft;
  return { left: fromLeft > 1, right: over - fromLeft > 1 };
}
