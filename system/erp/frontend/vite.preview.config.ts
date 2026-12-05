import base from "./vite.config";
import { defineConfig } from "vite";
import { fileURLToPath, URL } from "node:url";
export default defineConfig(async (env) => {
  const b = typeof base === "function" ? await base(env) : base;
  return {
    ...b,
    build: {
      ...b.build,
      rollupOptions: {
        ...b.build?.rollupOptions,
        // Only the native editor entry ships. studio.html used to be a second input
        // here, which put the old inspector at /static/studio.html on the deployed site.
        input: {
          "studio-preview": fileURLToPath(new URL("./studio-preview.html", import.meta.url)),
        },
      },
    },
  };
});
