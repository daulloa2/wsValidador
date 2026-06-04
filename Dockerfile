# Stage 1: Builder
FROM python:3.11-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DEBIAN_FRONTEND=noninteractive

# build-essential: compilar wheels nativos (cryptography, numpy)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

WORKDIR /app

RUN pip install --no-cache-dir \
    cryptography==41.0.7 \
    fastapi==0.104.1 \
    filelock==3.13.1 \
    filetype==1.2.0 \
    httptools==0.6.4 \
    httpx==0.25.2 \
    jwcrypto==1.5.6 \
    numpy==1.26.4 \
    onnxruntime==1.23.2 \
    opencv-python-headless==4.8.1.78 \
    orjson==3.10.18 \
    opentelemetry-api==1.29.0 \
    opentelemetry-exporter-otlp-proto-grpc==1.29.0 \
    opentelemetry-exporter-otlp-proto-http==1.29.0 \
    opentelemetry-exporter-prometheus==0.50b0 \
    opentelemetry-instrumentation==0.50b0 \
    opentelemetry-instrumentation-fastapi==0.50b0 \
    opentelemetry-instrumentation-logging==0.50b0 \
    opentelemetry-instrumentation-redis==0.50b0 \
    opentelemetry-instrumentation-requests==0.50b0 \
    opentelemetry-sdk==1.29.0 \
    passlib==1.7.4 \
    pillow==10.1.0 \
    prometheus-client==0.16.0 \
    protobuf==5.28.0 \
    psutil==5.9.6 \
    py-cpuinfo==9.0.0 \
    pycryptodome==3.19.0 \
    pydantic==2.5.0 \
    pydantic-settings==2.1.0 \
    pytesseract==0.3.13 \
    pyjwt==2.8.0 \
    pymupdf==1.24.0 \
    pyyaml==6.0.2 \
    rapidfuzz==3.14.3 \
    redis==5.0.1 \
    requests==2.32.4 \
    tqdm==4.67.1 \
    uvicorn==0.24.0 \
    uvloop==0.21.0

# Limpiar cache y docs del venv (~50MB)
RUN find /opt/venv -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true \
    && find /opt/venv -type f -name "*.py[co]" -delete \
    && rm -rf /opt/venv/share/doc /opt/venv/share/man \
    && rm -rf /opt/venv/lib/python3.11/site-packages/*/examples \
    && rm -rf /opt/venv/lib/python3.11/site-packages/*/docs

# Stage 2: Runtime
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    TZ=America/Guayaquil \
    PYTHONPATH=/app \
    PATH="/opt/venv/bin:$PATH" \
    HF_HUB_OFFLINE=1 \
    OMP_WAIT_POLICY=PASSIVE \
    TESSDATA_PREFIX=/app/models/tessdata

# Threads=1: evita contención en OCR/ONNX. La concurrencia la controla Semaphore(4).
ENV OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1

# Dependencias runtime: healthcheck, fuentes, OpenCV, OpenMP, Tesseract OCR
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    fonts-dejavu-core \
    libglib2.0-0 \
    libgomp1 \
    tesseract-ocr \
    tesseract-ocr-spa \
    tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && ln -snf "/usr/share/zoneinfo/${TZ}" /etc/localtime \
    && echo "${TZ}" > /etc/timezone \
    && useradd -m -u 1000 -s /bin/bash appuser \
    && rm -f /usr/share/tesseract-ocr/5/tessdata/eng.traineddata \
             /usr/share/tesseract-ocr/5/tessdata/osd.traineddata

WORKDIR /app

COPY --from=builder --chown=appuser:appuser /opt/venv /opt/venv

# Modelos ML
COPY --chown=appuser:appuser models/YoloFirmas/ /app/models/YoloFirmas/
COPY --chown=appuser:appuser models/tessdata/ /app/models/tessdata/

RUN mkdir -p /app/Logs /app/temp && \
    chown -R appuser:appuser /app

# Configuración de entorno (.env.development / .env.production)
COPY --chown=appuser:appuser .env.* /app/

# Código fuente (layer más volátil → última)
COPY --chown=appuser:appuser src/ /app/src/

USER appuser

EXPOSE 9001

HEALTHCHECK --interval=60s --timeout=10s --start-period=120s --retries=3 \
    CMD curl -sf --max-time 8 http://localhost:9001/health || exit 1

# 1 worker + uvloop + httptools | concurrency=10 para proteger memoria con PDFs grandes
CMD ["uvicorn", "src.WebApi.Main:app", \
     "--host", "0.0.0.0", \
     "--port", "9001", \
     "--workers", "1", \
     "--loop", "uvloop", \
     "--http", "httptools", \
     "--timeout-keep-alive", "65", \
     "--timeout-graceful-shutdown", "30", \
     "--log-level", "warning"]
