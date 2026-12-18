# ---- 1. build the React frontend ---------------------------------------
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2. Python API that also serves the built frontend -------------------
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 \
    STATIC_DIR=/app/static DATABASE_PATH=/app/data/exposure_lab.db
WORKDIR /app
# libgomp: xgboost / lightgbm. tesseract-ocr: reads text in screenshots and photos (English).
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/ml/artifacts ./ml/artifacts
COPY backend/data/hibp_breaches.json ./data/hibp_breaches.json
COPY --from=web /web/dist ./static
# Face Lock's face models (OpenCV Zoo, MIT / Apache-2.0) are inside ml/artifacts/face/
RUN useradd -m appuser && chown -R appuser /app
USER appuser
EXPOSE 8000
# Render (and most hosts) inject $PORT
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
