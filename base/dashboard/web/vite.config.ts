import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

import { fileURLToPath } from "node:url";

import { licenses } from "../../../tools/licenses.mjs";

// The sample API in ../server/sample.py. /sample/<scenario> switches what it answers.
const api = "http://127.0.0.1:9001";

export default defineConfig({
  plugins: [react(), tailwindcss(), licenses()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: { strictPort: true, proxy: { "/api": api, "/sample": api } },
});
