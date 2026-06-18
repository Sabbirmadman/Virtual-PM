"""SQLite compatibility shims so the app can run on SQLite (dev/test) as well as Postgres.

The ORM uses ``pgvector.sqlalchemy.Vector`` columns, which only exist on Postgres. Importing
this module registers a DDL compilation hook that maps ``Vector`` to plain ``JSON`` on SQLite so
``Base.metadata.create_all`` succeeds. Vector *operations* (cosine, etc.) are not used on SQLite —
the pipeline computes similarity in Python and embeddings fall back to deterministic hashes — so
the column is purely passive storage there. On Postgres this module is a no-op.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

try:
    from pgvector.sqlalchemy import Vector
    from sqlalchemy.ext.compiler import compiles

    @compiles(Vector, "sqlite")
    def _compile_vector_sqlite(element, compiler, **kw):  # pragma: no cover - DDL hook
        return "JSON"

    logger.debug("Registered Vector->JSON compilation for SQLite.")
except Exception as exc:  # pragma: no cover - pgvector not installed
    logger.debug("Vector SQLite shim not registered: %s", exc)
