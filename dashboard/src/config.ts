// Build-time settings (Vite inlines import.meta.env at build). Local `npm run dev` sets neither, so
// it talks to /api through the dev proxy (vite.config.ts) and shows every control.
//
// Hosted dashboard on Railway (dashboard/Dockerfile, decided 2 Dec):
//   VITE_API_BASE   the API's public URL, e.g. https://api-production-fedcae3e.up.railway.app
//   VITE_READ_ONLY  "true": hide every control that changes data. The API enforces the same rule
//                   (server/app/main.py: changes need API_KEY); this only avoids buttons that fail.
//                   Follow-up questions stay: they are open on the API, capped per hour.
export const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");
//
// Static copy (npm run build:static, docs/static-hosting.md):
//   VITE_STATIC     "true": no API. Data come from the files saved in public/data by
//                   tools/export_static.py. Always read-only, and no follow-up questions.
export const STATIC = import.meta.env.VITE_STATIC === "true";
export const READ_ONLY = STATIC || import.meta.env.VITE_READ_ONLY === "true";
