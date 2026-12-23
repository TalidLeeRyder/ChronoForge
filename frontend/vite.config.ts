import { cpSync } from "node:fs";
import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
export default defineConfig({
  plugins: [
    vue(),
    {
      name: "local-pdf-assets",
      writeBundle({ dir }) {
        // Keep fonts and East Asian character maps on the same origin as the paper.
        for (const name of [
          "cmaps",
          "standard_fonts",
          "wasm",
          "iccs",
          "LICENSE",
        ]) {
          cpSync(
            "node_modules/pdfjs-dist/" + name,
            dir + "/assets/pdfjs/" + name,
            { recursive: true },
          );
        }
      },
    },
  ],
  build: { target: "es2022" },
  server: {
    proxy: { "/api": { target: "http://127.0.0.1:8765", changeOrigin: false } },
  },
});
