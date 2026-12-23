import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

import { fileURLToPath } from "node:url";

import { licenses } from "../../tools/licenses.mjs";

// The programs on this computer, see README.md. /sample/<scenario> switches what the dashboard's one answers.
const dashboard = "http://127.0.0.1:9001";

export default defineConfig({
  plugins: [react(), tailwindcss(), licenses()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  // The bar over apps uses this font too, so it needs a name that stays the same.
  build: {
    rollupOptions: {
      output: { assetFileNames: ({ names }) => (names.includes("geist-latin-wght-normal.woff2") ? "assets/[name][extname]" : "assets/[name]-[hash][extname]") },
    },
  },
  server: {
    port: 5174,
    strictPort: true,
    proxy: {
      "/api/services": "http://127.0.0.1:9000",
      "/api/apps": "http://127.0.0.1:9002",
      "/api/dashboard": { target: dashboard, rewrite: (path) => path.replace("/api/dashboard", "/api") },
      "/sample": dashboard,
    },
  },
});
