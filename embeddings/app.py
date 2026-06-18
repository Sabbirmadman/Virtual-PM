"""BGE-M3 embeddings microservice for Virtual PM.

Exposes a tiny FastAPI app:

* ``POST /embed``  -> ``{"texts": [...]}`` => ``{"embeddings": [[float, ...], ...]}``
  Each vector is the BGE-M3 *dense* representation, dimension **1024**.
* ``GET  /health`` -> ``{"status": "ok"}``

The model (``BAAI/bge-m3``) is loaded **once**, lazily, and guarded so that the
container can answer ``/health`` immediately while the (large) weights load in
the background. ``/embed`` blocks until the model is ready.

BGE-M3 produces multilingual (100+ languages) 1024-dim dense vectors, which is
why it works for JA<->EN cross-lingual matching in this project.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import List

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("bge-m3")

MODEL_NAME = "BAAI/bge-m3"
EMBED_DIM = 1024  # BGE-M3 dense vector dimension (matches backend settings.embeddings_dim)
BATCH_SIZE = 12
MAX_LENGTH = 8192

# ---------------------------------------------------------------------------
# Lazy, thread-safe model loading.
#
# The import of FlagEmbedding / torch is deferred into the loader so that this
# module can be imported (and syntax-checked) in environments where those heavy
# deps are not installed. ``/health`` works without the model; ``/embed`` waits
# for the model to finish loading.
# ---------------------------------------------------------------------------
_model = None
_model_error: Exception | None = None
_model_lock = threading.Lock()
_load_started = False


def _load_model() -> None:
    """Load the BGE-M3 model exactly once (idempotent, thread-safe)."""
    global _model, _model_error, _load_started
    with _model_lock:
        if _model is not None or _model_error is not None or _load_started:
            return
        _load_started = True

    logger.info("Loading model %s (this may take a while)...", MODEL_NAME)
    start = time.perf_counter()
    try:
        from sentence_transformers import SentenceTransformer  # heavy import, deferred

        model = SentenceTransformer(MODEL_NAME, device="cpu")
        # BGE-M3 supports up to 8192 tokens; raise the cap from the ST default.
        model.max_seq_length = MAX_LENGTH
        elapsed = time.perf_counter() - start
        logger.info("Model %s loaded in %.1fs", MODEL_NAME, elapsed)
        with _model_lock:
            _model = model
    except Exception as exc:  # noqa: BLE001 - surface load failure via /embed
        logger.exception("Failed to load model %s", MODEL_NAME)
        with _model_lock:
            _model_error = exc


def _get_model():
    """Return the loaded model, triggering the load if needed.

    Raises ``RuntimeError`` if the model failed to load.
    """
    if _model is None and _model_error is None:
        _load_model()
    if _model_error is not None:
        raise RuntimeError(f"model failed to load: {_model_error}") from _model_error
    return _model


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class EmbedRequest(BaseModel):
    texts: List[str]


class EmbedResponse(BaseModel):
    embeddings: List[List[float]]


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(title="BGE-M3 Embeddings", version="1.0.0")


@app.on_event("startup")
def _startup() -> None:
    """Kick off model loading in a background thread so /health stays responsive."""
    threading.Thread(target=_load_model, name="bge-m3-loader", daemon=True).start()


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/embed", response_model=EmbedResponse)
def embed(req: EmbedRequest) -> EmbedResponse:
    texts = req.texts
    if not texts:
        return EmbedResponse(embeddings=[])

    try:
        model = _get_model()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # sentence-transformers returns a numpy (N, 1024) array of normalized dense vectors.
    dense = model.encode(
        texts, batch_size=BATCH_SIZE, normalize_embeddings=True, show_progress_bar=False
    )

    # Convert numpy array into plain Python lists of floats.
    embeddings = [[float(x) for x in vec] for vec in dense]
    return EmbedResponse(embeddings=embeddings)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8081)
