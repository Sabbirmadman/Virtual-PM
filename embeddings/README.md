# BGE-M3 Embeddings Microservice

A small, self-hosted FastAPI service that turns text into **1024-dimensional
dense embeddings** using [`BAAI/bge-m3`](https://huggingface.co/BAAI/bge-m3) via
[FlagEmbedding](https://github.com/FlagOpen/FlagEmbedding), running on **CPU**.

BGE-M3 is **multilingual** (100+ languages). Its 1024-dim dense vectors share a
single embedding space across languages, which is what makes **Japanese ↔ English
cross-lingual matching** work for the Virtual PM project (a JA query can retrieve
EN content and vice versa).

## API contract

The Virtual PM backend (`backend/app/llm/embeddings.py`) calls this service.

### `POST /embed`

Request:

```json
{ "texts": ["こんにちは世界", "Hello world"] }
```

Response — one vector per input text, order preserved, each of dimension **1024**:

```json
{ "embeddings": [[0.0123, -0.0456, ...], [0.0789, ...]] }
```

Empty input returns `{ "embeddings": [] }`.

### `GET /health`

```json
{ "status": "ok" }
```

`/health` responds immediately, even while the model is still loading. `/embed`
blocks until the model is ready and returns **503** if the model failed to load.

## Build

> ⚠️ The image is **large (~5GB)**: CPU torch wheels plus the ~2.2GB `bge-m3`
> weights, which are **pre-downloaded at build time** and baked into the image so
> container startup is fast (no 2.2GB download at boot). This is expected.

```bash
docker build -t virtual-pm-embeddings ./embeddings
```

## Run

```bash
docker run --rm -p 8081:8081 virtual-pm-embeddings
```

Then point the backend at it (e.g. `EMBEDDINGS_URL=http://localhost:8081`).

Quick check:

```bash
curl http://localhost:8081/health
curl -X POST http://localhost:8081/embed \
  -H 'Content-Type: application/json' \
  -d '{"texts": ["Hello world", "こんにちは"]}'
```

## Local development (without Docker)

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 8081
```

The first request triggers the ~2.2GB model download to your Hugging Face cache
(`$HF_HOME`) if it isn't already present.

## Notes

* **Dimension is 1024** — matches `settings.embeddings_dim` in the backend.
* Encoding params: `batch_size=12`, `max_length=8192`.
* The model loads **once** at startup in a background thread.
