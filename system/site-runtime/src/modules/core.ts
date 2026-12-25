// /_m/<hash>/core.js: the one script a page loads itself (src/core.ts).
import { boot } from '../core';

/** The modules this build holds, set by build.mjs. */
declare const __MZ_MODULES__: readonly string[];

boot(window, import.meta.url, __MZ_MODULES__);
