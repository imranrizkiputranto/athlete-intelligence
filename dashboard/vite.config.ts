import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// The dev server proxies API calls to the FastAPI server, by default the local one on :8080.
// To view the hosted server instead, put in dashboard/.env.local (git-ignored):
//   RUNPOD_API=https://<railway domain>
//   RUNPOD_API_KEY=<API_KEY>
// The proxy adds the key on the way out, so it never reaches the browser.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "RUNPOD_");  // dashboard/.env.local (vite runs from dashboard/)
  const target = env.RUNPOD_API || "http://127.0.0.1:8080";
  return {
    plugins: [react()],
    server: {
      port: 5173,
      proxy: {
        "/api": {
          target,
          changeOrigin: true,
          headers: (env.RUNPOD_API_KEY ? { "X-Api-Key": env.RUNPOD_API_KEY } : {}) as Record<string, string>,
        },
      },
    },
  };
});
