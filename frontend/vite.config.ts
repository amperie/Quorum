import { defineConfig } from "vite";

export default defineConfig({
  base: "/assets/",
  build: {
    outDir: "../src/quorum/web/static/dist",
    emptyOutDir: true,
    rollupOptions: {
      output: {
        entryFileNames: "workspace.js",
        assetFileNames: "workspace.[ext]",
        chunkFileNames: "[name]-[hash].js",
      },
    },
  },
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
});
