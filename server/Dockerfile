# Running Pod API for Railway (CTI-14). Build context = repo root, because the server runs
# the Pipeline in-process from ../analysis:
#     docker build -f server/Dockerfile -t runpod-server .
# Railway builds it as set in .railway/railway.ts (dockerfilePath server/Dockerfile, repo-root context).
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.8.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONUNBUFFERED=1

# Dependencies first, so code changes do not reinstall them.
WORKDIR /app/server
COPY server/pyproject.toml server/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY analysis /app/analysis
COPY server /app/server

# Raw files go on the Railway volume, mounted at /data (set the mount path when adding it).
ENV PATH=/app/.venv/bin:$PATH \
    DATA_DIR=/data
EXPOSE 8080

# Railway sets PORT; 8080 locally. Proxy headers so request URLs keep https behind Railway's proxy.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*'"]
