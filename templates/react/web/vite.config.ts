import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Where "pinest try" runs the program. "npm run dev" passes everything under /api on to it.
const program = "http://localhost:8400";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  // The licenses of the packages in the page. Many of them ask for that when it's shared.
  build: { license: { fileName: "licenses.md" }, assetsInlineLimit: 0 },
  server: { proxy: { "/api": { target: program, headers: { origin: program } } } },
});
