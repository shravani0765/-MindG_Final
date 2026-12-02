# syntax=docker/dockerfile:1
# Build:  make models && docker build -t mindguard .
# Run:    docker run -p 8000:8000 -v mindguard-data:/data \
#           -e MINDGUARD_ENC_KEY=... -e COOKIE_SECURE=true mindguard

FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
# onnxruntime-node arrives through transformers.js (only the browser runtime is used); without this
# its install script downloads CUDA binaries from GitHub on linux/x64, so offline builds would fail.
ENV ONNXRUNTIME_NODE_INSTALL_CUDA=skip
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MINDGUARD_ENV=production \
    DATABASE_URL=sqlite:////data/mindguard.db \
    FRONTEND_DIST=/app/frontend/dist
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist /app/frontend/dist
# Model files are not in git; `make models` (or ml/export_onnx.py) puts them in backend/app/models first.
RUN for m in emotion/model.onnx crisis/model.onnx minilm/model.onnx; do \
      test -f app/models/$m || (echo "backend/app/models/$m missing: run 'make models' before building" && exit 1); done
RUN useradd --system --uid 10001 mindguard && mkdir -p /data && chown mindguard /data
USER mindguard
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
