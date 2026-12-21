import solid from "@astrojs/solid-js";
import { defineConfig } from "astro/config";

// In development the pages come from Astro and the data from the API (`uv run pipelines api`),
// so `/api` is passed on to it. A build is static files that the API itself serves.
const apiPort = process.env.JUST_DNA_API_PORT ?? "3007";

export default defineConfig({
  output: "static",
  integrations: [solid()],
  vite: {
    server: {
      proxy: {
        "/api": `http://127.0.0.1:${apiPort}`,
      },
    },
  },
});
