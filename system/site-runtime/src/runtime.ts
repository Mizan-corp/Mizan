/** What core hands every module it loads (ADR-021 D10). */
export interface Runtime {
  /** The page's <html>. */
  readonly root: HTMLElement;
  /** Says something happened: an `mz:<name>` event on the document. */
  emit(name: string, detail?: unknown): void;
  /** Listens for `mz:<name>`; returns the function that stops listening. */
  on(name: string, listener: (detail: unknown) => void): () => void;
  /** A short vibration on touch screens, for a tap that changed something. */
  haptic(ms?: number): void;
}

/** A module core loads when the page names it: `init` runs once, after the page is parsed. */
export interface RuntimeModule {
  init(runtime: Runtime): void | Promise<void>;
}
