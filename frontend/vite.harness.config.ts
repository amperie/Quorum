import { defineConfig } from "vite";

export default defineConfig({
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
