# BGE-M3 embeddings microservice.
#
# NOTE: the resulting image is LARGE (~5GB) — torch CPU wheels plus the baked-in
# ~2.2GB BAAI/bge-m3 weights. That is expected and intentional: pre-baking the
# model means container start is fast (no 2.2GB download at boot).
FROM python:3.12-slim

# Cache model weights inside the image (baked into a layer).
ENV HF_HOME=/models \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Build/runtime deps for FlagEmbedding + tokenizers, plus curl for healthcheck.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        git \
        curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install CPU-only torch first (from the PyTorch CPU index) so the rest of the
# deps do not drag in the multi-GB CUDA wheels.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

# Then the application deps.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download the model at BUILD time so it is cached under $HF_HOME (/models)
# and baked into the image layer — no download on container start.
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-m3', device='cpu')"

COPY app.py .

EXPOSE 8081

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://localhost:8081/health || exit 1

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8081"]
