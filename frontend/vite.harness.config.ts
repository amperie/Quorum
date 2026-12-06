import { defineConfig } from "vite";

export default defineConfig({
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    outDir: "../data/ui-tests",
    emptyOutDir: true,
    lib: {
      entry: "src/harness.ts",
      name: "QuorumEvidenceTests",
      formats: ["iife"],
      fileName: () => "harness.js",
    },
  },
});
