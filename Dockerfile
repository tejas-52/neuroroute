# NeuroRoute: one image serving the API and the built dashboard on port 8000.

# ---- dashboard build
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npx vite build

# ---- API
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
# a Unicode font for generated PDF letters (dashes, quotes, the rupee sign)
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
COPY backend/ backend/
COPY config/ config/
COPY data/ data/
COPY benchmark/ benchmark/
COPY scripts/ scripts/
COPY --from=web /web/dist frontend/dist
RUN useradd --create-home --uid 10001 neuroroute && mkdir -p var && chown -R neuroroute var benchmark
USER neuroroute
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
WORKDIR /app/backend
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
