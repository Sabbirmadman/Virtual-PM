# Virtual PM — Backend

The core domain API + MCP server for the AI Requirements Manager. FastAPI · SQLAlchemy 2.0
async (asyncpg) · Pydantic v2 · pgvector · Alembic · SAQ + Redis · FastMCP. See
[`../docs/architecture.md`](../docs/architecture.md) for the full topology and
[`BUILD_CONTRACT.md`](BUILD_CONTRACT.md) for the layer interfaces.

---

## Layout

```
app/        FastAPI app (api, services, schemas, models, state, llm, pipeline, workers, mcp)
migrations/ Alembic env + versions (CREATE EXTENSION vector; + all tables)
scripts/    seed.py (demo data) · run_worker.py (SAQ worker entrypoint)
tests/      pytest-asyncio suite (SQLite/aiosqlite — no live services needed)
Dockerfile          API image
Dockerfile.worker   worker image (adds ingestion extras)
```

---

## Run locally (no Docker)

You need a PostgreSQL with the `pgvector` extension and (for the worker) a Redis. The app and
embeddings layers degrade gracefully offline — there is a deterministic **hash-based embedding
fallback** when the BGE-M3 service is unreachable, and the `LLMClient` has fallbacks — so a dev
smoke test runs without OpenAI/Anthropic keys or a GPU.

```bash
cd backend

# 1. Virtualenv + install (with dev extras for tests/lint).
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# 2. Configure environment.
cp .env.example .env               # then edit DATABASE_URL / REDIS_URL / API keys as needed

# 3. Create the schema (runs CREATE EXTENSION vector + all tables).
alembic upgrade head

# 4. Run the API (REST at /api, MCP at /mcp, docs at /api/docs).
uvicorn app.main:app --reload      # http://localhost:8000

# 5. (optional) Run the SAQ worker for ingestion + intelligence passes.
python -m scripts.run_worker

# 6. Seed a demo project + a tiny text source and kick off processing.
python -m scripts.seed
```

### Tests

The suite uses an in-memory SQLite (aiosqlite) database, so **no Postgres/Redis/LLM is needed**.
pgvector `Vector` columns are registered as a no-op JSON type for SQLite in `tests/conftest.py`.

```bash
cd backend
PYTHONPATH=. python -m pytest -q
```

What's covered: the requirement **state-machine gate** (vague/conflict/blocking-question all
block `READY`; legal transition writes an `Event`; illegal transitions raise), a `/health`
ASGI smoke test, and import smoke tests. Tests needing optional/heavy deps skip with a reason.

---

## Run with Docker Compose

From the **repo root** (one level up):

```bash
cp backend/.env.example backend/.env      # supply real API keys for live LLM/embeddings
docker compose up --build
```

What happens:

- **db** (`pgvector/pgvector:pg16`) and **redis** (`redis:7.2-alpine`) come up with healthchecks;
  Postgres is on the **internal network only** (not exposed).
- **api** waits for them, runs **`alembic upgrade head` automatically**, then serves uvicorn.
- **worker** runs the SAQ worker (`python -m scripts.run_worker`).
- **frontend** (Next.js) builds and serves on 3000 (internal).
- **nginx** terminates on **80/443** and routes `/` → frontend, `/api` → api, `/mcp` → api.

Then open:

- **API docs:** http://localhost/api/docs
- **Health:** http://localhost/api/health  (or http://localhost/health on the api service)
- **MCP endpoint (Streamable-HTTP):** http://localhost/mcp

> Validate the compose file without starting it: `docker compose config`.

### Embeddings service (optional)

BGE-M3 is **not containerized in this repo**. The `embeddings` service in `docker-compose.yml`
is a commented placeholder, and the backend uses its **hash-based fallback** when
`EMBEDDINGS_URL` is unreachable — so the stack runs fully offline. To enable real embeddings,
provide an image that serves `POST /embed {"texts":[...]} -> {"embeddings":[[...]]}` on `8081`,
uncomment the `embeddings` service, and the `EMBEDDINGS_URL` override is already wired.

---

## Offline-friendly fallbacks (summary)

| External service | Fallback |
|---|---|
| BGE-M3 embeddings (`EMBEDDINGS_URL`) | deterministic hash-based vectors (`app/llm/embeddings.py`) |
| OpenAI / Anthropic LLM | provider fallbacks in `LLMClient`; no keys needed for a dev smoke test |
| Redis / SAQ worker | uploads/seed degrade to leaving sources `pending` if the worker layer is absent |
| Docling/Unstructured/OCR | plain-text ingestion fallback always works |
