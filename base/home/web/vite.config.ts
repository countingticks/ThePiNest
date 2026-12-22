import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

import { fileURLToPath } from "node:url";

import { licenses } from "../../../tools/licenses.mjs";

export default defineConfig({
  plugins: [react(), tailwindcss(), licenses()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    // During development, forward API calls to the Python service.
    proxy: { "/api": "http://127.0.0.1:9000" },
  },
});
