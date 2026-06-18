# BUILD CONTRACT — Virtual PM backend

This is the **binding interface contract** for parallel construction. Every agent MUST follow the
names, signatures, and ownership boundaries here so independently-built layers compose. If you need
something not specified, add a thin adapter in YOUR module rather than editing another module's
files. Design rationale lives in `../docs/` (architecture, data-model, tech-stack, decisions).

## Stack (fixed)
Python 3.12 · FastAPI · SQLAlchemy 2.0 **async** (asyncpg) · Pydantic v2 · pgvector · Alembic ·
Instructor (+ openai, anthropic) · SAQ + Redis (NOT arq) · graspologic (Leiden) · NetworkX ·
`mcp` SDK (FastMCP). Embeddings (BGE-M3) are served over HTTP — backend only holds an HTTP client.

## Directory ownership (do not edit files outside your set)
| Owner | Paths |
|---|---|
| **Foundation (already done)** | `app/core/`, `app/db/`, `app/models/enums.py`, `app/main.py`, this file |
| **Agent A — models & state** | `app/models/*.py` (except enums.py), `app/state/`, `migrations/`, `alembic.ini` |
| **Agent B — LLM** | `app/llm/` |
| **Agent C — API & services** | `app/api/`, `app/services/`, `app/schemas/` |
| **Agent D — pipeline & workers** | `app/pipeline/`, `app/workers/` |
| **Agent E — MCP** | `app/mcp/` |
| **Agent F — infra/tests/frontend** | `docker-compose.yml`, `Dockerfile*`, `scripts/`, `tests/`, `frontend/`, top-level `backend/README.md` |

## Shared imports every agent may rely on
```python
from app.core.config import settings          # Settings singleton
from app.db.base import Base, UUIDMixin, TimestampMixin
from app.db.session import get_session, SessionFactory, engine
from app.models import <Model>                 # all ORM models re-exported here (Agent A)
from app.models.enums import (                  # already exists — DONE
    SourceType, RequirementStatus, Readiness, GoalStatus, FeatureStatus,
    ComponentKind, LinkTargetType, LinkRelation, ClusterDimension, ChangeKind,
    ProposalStatus, ConflictStatus, QuestionStatus, VersionAuthor, Severity,
    TraceTargetType, REQUIREMENT_TRANSITIONS, GATED_STATUSES,
)
```

## Agent A — ORM models (exact class names + key columns)
Use SQLAlchemy 2.0 `Mapped[...]` / `mapped_column`. **All UUID PKs** (`UUIDMixin`), **all
timestamps** (`TimestampMixin`). **Every tenant-scoped table has `project_id: Mapped[UUID]` FK →
`project.id`, indexed.** Re-export every model from `app/models/__init__.py`. Embedding columns use
`pgvector.sqlalchemy.Vector(settings.embeddings_dim)` and are **nullable** (filled by the pipeline).

- **Project** (`project`): name, slug(unique), llm_provider, llm_model, canonical_lang, default_output_lang, created_at.
- **ProjectIntent** (`project_intent`): project_id, vision_summary(Text), current_direction(Text), confidence(Float), updated_at.
- **Goal** (`goal`): project_id, intent_id→project_intent, title, description(Text), priority(int), status:GoalStatus, source_evidence(JSON list of source ids).
- **Feature** (`feature`): project_id, goal_id→goal, title, description(Text), status:FeatureStatus, pct_complete(Float default 0).
- **DirectionEvent** (`direction_event`): project_id, intent_id, summary(Text), trigger_source_id→source(nullable), prev_direction(Text), new_direction(Text), created_at.
- **Source** (`source`): project_id, type:SourceType, channel(str), original_uri(str, blob pointer), parsed_text(Text, nullable), lang(str, nullable), received_at, status(str: pending/parsed/failed).
- **Extraction** (`extraction`): project_id, source_id→source, source_span(JSON {page,start,end,quote}), raw_text(Text), ears_text(Text), user_story(Text), acceptance_criteria(JSON list), goal_hint(str,nullable), feature_hint(str,nullable), confidence(Float), embedding:Vector(nullable), requirement_id→requirement(nullable, set after promotion).
- **Requirement** (`requirement`): project_id, req_key(str, unique per project, e.g. "REQ-12"), parent_req_id→requirement(nullable), title, current_text(Text, EARS), source_lang(str), canonical_lang(str), text_by_lang(JSON dict lang→text), status:RequirementStatus(default DRAFT), readiness:Readiness(default UNKNOWN), feature_id→feature(nullable), current_version_id→requirement_version(nullable), embedding:Vector(nullable).
- **RequirementVersion** (`requirement_version`): project_id, requirement_id→requirement, text(Text), author:VersionAuthor, reason(Text), supersedes_id→requirement_version(nullable), created_at. **Immutable** (no updates).
- **Component** (`component`): project_id, kind:ComponentKind, name, canonical_description(Text), owner_feature_id→feature(nullable), is_shared(bool default False), embedding:Vector(nullable).
- **RequirementLink** (`requirement_link`): project_id, from_req_id→requirement, target_type:LinkTargetType, target_id(UUID), relation:LinkRelation. (M:N edges.)
- **ClusterTag** (`cluster_tag`): project_id, requirement_id→requirement, dimension:ClusterDimension, value(str).
- **ChangeProposal** (`change_proposal`): project_id, requirement_id→requirement(nullable for NEW), kind:ChangeKind, before(Text,nullable), after(Text,nullable), evidence(JSON extraction ids), diff(JSON,nullable), status:ProposalStatus(default PENDING), reviewer(str,nullable), decided_at(nullable), batch_id(UUID,nullable for batch approval).
- **QualityFinding** (`quality_finding`): project_id, requirement_id→requirement, rule(str), severity:Severity, span(JSON,nullable), suggestion(Text).
- **Conflict** (`conflict`): project_id, req_a_id→requirement, req_b_id→requirement, type(str), explanation(Text), similarity(Float), status:ConflictStatus(default OPEN).
- **ClarificationQuestion** (`clarification_question`): project_id, text(Text), lang(str), affects(JSON requirement ids), status:QuestionStatus(default DRAFT), answer_source_id→source(nullable).
- **TraceLink** (`trace_link`): project_id, requirement_id→requirement, target_type:TraceTargetType, target_ref(str), created_by(str).
- **Event** (`event`): project_id, entity_type(str), entity_id(UUID), action(str), payload(JSON), actor(str), created_at. (Append-only audit log.)

### Agent A — state machine (`app/state/machine.py`)
```python
class TransitionError(Exception): ...

def can_transition(current: RequirementStatus, target: RequirementStatus) -> bool: ...

async def transition_requirement(
    session, requirement, target: RequirementStatus, *, actor: str, reason: str
) -> None:
    """Validate against REQUIREMENT_TRANSITIONS; if target in GATED_STATUSES, enforce the gate
    (no open Conflict on this requirement AND no unanswered blocking ClarificationQuestion that
    affects it AND readiness == READY); write an Event row; raise TransitionError on violation."""
```
Also provide `async def gate_blockers(session, requirement) -> list[str]` returning human-readable
reasons the requirement cannot enter a gated status (empty list = clear).

### Agent A — Alembic
Configure `migrations/env.py` for async engine + `target_metadata = Base.metadata`, importing
`app.models` so all tables register. Provide an initial migration that `CREATE EXTENSION IF NOT
EXISTS vector;` then creates all tables. `alembic.ini` uses `settings.database_url`.

## Agent B — LLM layer (`app/llm/`)
Provider-agnostic client; Instructor over OpenAI Structured Outputs / Anthropic tool-use.
```python
# app/llm/client.py
from pydantic import BaseModel
T = TypeVar("T", bound=BaseModel)

class LLMConfig(BaseModel):
    provider: str  # "openai" | "anthropic"
    model: str
    api_key: str | None = None

class LLMClient:
    def __init__(self, config: LLMConfig): ...
    async def extract(self, prompt: str, response_model: type[T], *, system: str | None = None) -> T: ...
    async def classify(self, prompt: str, response_model: type[T], *, system: str | None = None) -> T: ...
    async def adjudicate(self, prompt: str, response_model: type[T], *, system: str | None = None) -> T: ...
    async def draft(self, prompt: str, response_model: type[T], *, system: str | None = None) -> T: ...

def get_llm_client(project) -> LLMClient:
    """Build an LLMClient from a Project's provider/model (falling back to settings)."""
```
Centralize retries (tenacity), timeouts, and prompt-cache-friendly prompt assembly (static system
text first). Provide an `app/llm/embeddings.py` with
`async def embed_texts(texts: list[str]) -> list[list[float]]` calling the BGE-M3 HTTP service at
`settings.embeddings_url` (POST `/embed` `{"texts": [...]}` -> `{"embeddings": [[...]]}`); include a
deterministic fake-embedding fallback when the service is unreachable (hash-based) so dev works
offline. Also expose `app/llm/schemas.py` with the Pydantic response models the pipeline needs:
`ExtractedRequirement`, `ExtractionResult(list)`, `ChangeVerdict`, `QualityReport`,
`ConflictVerdict`, `ComponentMention`, `IntentSummary`, `ClarificationDraft`.

## Agent C — API & services (`app/api/`, `app/services/`, `app/schemas/`)
- `app/api/__init__.py` exposes `api_router: APIRouter` aggregating routers under `app/api/routers/`:
  projects, sources, requirements, proposals (review queue + batch approve), conflicts, questions,
  components, progress, graph.
- Pydantic **API** schemas live in `app/schemas/` (separate from ORM and from LLM schemas).
- Services in `app/services/` hold business logic; routers stay thin. Use `get_session` dependency.
- **Tenant scoping:** every list/read/write is filtered by `project_id` (path param
  `/api/projects/{project_id}/...`). Provide a `services/requirements.py` that calls
  `app.state.machine.transition_requirement` for status changes (never mutate status directly).
- Review queue endpoints: list proposals, approve/edit/reject single, **batch approve** by
  `batch_id` with per-item override. Approving a proposal writes a new `RequirementVersion`
  (immutable) and updates `requirement.current_version_id` + `current_text`.
- Progress service computes per-goal/feature/requirement completion roll-ups (used by MCP too — put
  the reusable computation in `app/services/progress.py` so Agent E imports it).

## Agent D — pipeline & workers (`app/pipeline/`, `app/workers/`)
Pure-ish functions in `app/pipeline/` (take a session + ids, do the work), orchestrated by SAQ
tasks in `app/workers/`. Use Agent B's `LLMClient`/embeddings and Agent A's models. Stages:
`ingest.py` (parse Source → parsed_text + chunks; Docling optional, plain-text fallback always
works), `extract.py` (LLM → Extraction rows + embeddings), and `intelligence/` with
`change.py D1`, `quality.py D2`, `conflict.py D3`, `shared_component.py D4`, `intent.py D5`,
`clarify.py D6`, plus `graph.py` (build NetworkX from RequirementLink/ClusterTag, run
`graspologic.partition.leiden` with a NetworkX `louvain_communities` fallback, cache clusters).
`app/workers/queue.py` defines the SAQ `settings`/`Queue`; `app/workers/tasks.py` registers task
functions `ingest_source`, `run_intelligence`, `rebuild_graph`. Stages must **propose, not commit**
(write ChangeProposal/Conflict/etc.; never auto-approve). Provide
`async def process_source(session, source_id)` that chains ingest→extract→intelligence and is what
the API enqueues. Everything must degrade gracefully without external services (LLM/embeddings) by
using Agent B's fallbacks, so a dev smoke test runs offline.

## Agent E — MCP server (`app/mcp/`)
`app/mcp/__init__.py` exposes `mount_mcp(app: FastAPI) -> None` mounting a FastMCP server
(Streamable-HTTP) at `/mcp`. Tools (see docs/mcp-server.md): `search_requirements`,
`get_requirement`, `get_requirement_history`, `list_open_questions`, `list_blocked_requirements`,
`check_code_against_requirement`, `link_commit_to_requirement`, `get_project_progress`,
`get_project_intent`, `get_goal_progress`, `check_alignment`, `find_shared_components`,
`get_component_consumers`, `get_requirement_graph`. Each tool takes a `project_id` arg, validates
input, paginates list results, and reads via `SessionFactory`. Reuse `app/services/progress.py`.
`check_code_against_requirement`/`check_alignment` use `app/llm` with the project's config.

## Agent F — infra/tests/frontend
- `docker-compose.yml`: services `db` (pgvector/pgvector:pg16, not externally exposed),
  `redis` (`redis:7.2-alpine`), `api` (uvicorn app.main:app), `worker` (SAQ worker),
  `embeddings` (placeholder image/port 8081), `frontend`, `nginx` (TLS, routes `/`→frontend,
  `/api`→api, `/mcp`→api). Healthchecks on db/redis. `.env` via env_file.
- `Dockerfile` (API) and `Dockerfile.worker` (adds ingestion extras).
- `scripts/seed.py`: create a demo project + a tiny text Source and enqueue processing.
- `tests/`: pytest-asyncio. At minimum: state-machine gate tests (vague/conflict blocks READY),
  a requirements CRUD+approval test (SQLite/aiosqlite or a test Postgres), and an LLM-fallback test.
  Skip tests needing live services with marks.
- `frontend/`: Next.js + shadcn scaffold with a project switcher + review-queue page calling
  `/api`. A minimal but real scaffold is fine; do not block on it.
- `backend/README.md`: how to run (compose up, alembic upgrade, seed, open /docs and /mcp).

## Conventions
- Async everywhere (`async def`, await DB). No sync DB calls.
- Timezone-aware UTC timestamps.
- Never edit another agent's directory. Communicate via the interfaces above.
- If an interface here is ambiguous, pick the simplest thing that satisfies the signature and note
  it in a `# CONTRACT-NOTE:` comment.
