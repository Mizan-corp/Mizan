// How long the tests of a screen wait for what they look for (findBy…, waitFor): ten seconds, for every file. The usual one second
// is not enough on a busy machine, and a different test went red each time. A test of its own time limit is in vitest.config.ts:
// longer than this, so a real failure says what never came and not "timed out". A wait ends the moment the thing is there, so only a
// failing test takes longer. Where something goes away by itself (a toast), check it another way: a wait for "gone" outlives it.
if (typeof document !== "undefined") {
  const { configure } = await import("@testing-library/react");
  configure({ asyncUtilTimeout: 10_000 });
}
