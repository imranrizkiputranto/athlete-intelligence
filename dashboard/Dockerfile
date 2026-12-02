# Hosted dashboard for Railway (decided 2 Dec): a separate service from the API, so dashboard
# changes never restart the server that receives the phones' data. Build context = repo root:
#     docker build -f dashboard/Dockerfile -t runpod-dashboard .
# Railway builds it as set in .railway/railway.ts and passes the service's variables named below
# as build arguments. Vite bakes them into the files (src/config.ts).

FROM node:22-alpine AS build
WORKDIR /app
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci
COPY dashboard/ ./
ARG VITE_API_BASE
ARG VITE_READ_ONLY=true
ENV VITE_API_BASE=$VITE_API_BASE VITE_READ_ONLY=$VITE_READ_ONLY
RUN test -n "$VITE_API_BASE" || (echo "VITE_API_BASE (the API's public URL) is required" && exit 1)
RUN npm run build

# Static files only: Caddy serves them and sends every unknown path to index.html, so links such
# as /runs/<id> work when opened directly or reloaded. Railway sets PORT.
FROM caddy:2.8-alpine
COPY dashboard/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
