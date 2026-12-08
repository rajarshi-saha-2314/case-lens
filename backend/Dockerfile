# Build context: repository root (needs ./data for policies + watchlist).
# ---- builder: resolve deps with uv and bake the embedding model into the image ----
FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
# Download the fastembed model at build time so the container never fetches it at runtime.
ENV FASTEMBED_CACHE_PATH=/opt/fastembed_cache
RUN .venv/bin/python -c "from fastembed import TextEmbedding; \
TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/opt/fastembed_cache'); print('model cached')"

# ---- runtime ----
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/backend/.venv/bin:$PATH" \
    FASTEMBED_CACHE_PATH=/opt/fastembed_cache \
    HF_HUB_OFFLINE=1 \
    OMP_NUM_THREADS=1
WORKDIR /app/backend
RUN useradd --create-home appuser
COPY --from=builder --chown=appuser /app/backend/.venv ./.venv
COPY --from=builder --chown=appuser /opt/fastembed_cache /opt/fastembed_cache
COPY --chown=appuser data /app/data
COPY --chown=appuser backend /app/backend
USER appuser
EXPOSE 8000
# Render injects $PORT; default to 8000 locally. One worker keeps memory low on the free tier.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
