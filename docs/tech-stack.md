# Virtual PM — Technology Stack Reference

This document is the engineering reference for every technology chosen in the
[Plan](../Plan.md) ("Full architecture & component stack" table). For each pick it records
what the technology is, the role it plays in the AI Requirements Manager, its license (the
plan mandates **no GPL/copyleft in the production path** and a **self-hostable** stack), and
the alternatives considered. Facts (versions, licenses, multilingual/Japanese support) were
verified against vendor sources as of **June 2026**; where a claim could not be confirmed —
or where reality differs from the plan — a **Verification notes** callout flags it honestly
rather than inventing detail.

> **Four of the plan's claims did not survive verification — all now resolved** (full rationale
> in [decisions.md](decisions.md)): the Leiden path via `leidenalg`/`igraph` is **GPL-2+
> copyleft** → switched to **`graspologic` (MIT)**; **`arq` is maintenance-only** → switched to
> **SAQ (MIT)**; the plan's "avoid D3 (GPL-3)" rationale is **wrong — D3 is ISC/BSD-3,
> permissive** → Sigma.js kept on performance grounds, not license; WhisperX is **BSD-2, not
> MIT** (still permissive — no change). None were blockers; the first two changed sourcing.

---

## Summary table

| Layer | Choice | License | Role |
|---|---|---|---|
| **LLM & structured output** | gpt-5-mini behind a provider-agnostic `LLMClient` | Proprietary (API) | Default reasoning/extraction model; provider-swappable (OpenAI/Anthropic) |
| | Instructor | MIT | Pydantic-validated structured outputs with retry, multi-provider |
| | Pydantic AI | MIT | Optional agent framework if the pipeline grows beyond sequential calls |
| | FastAPI + Pydantic v2 | MIT | Async API; domain models = LLM schemas |
| **Data & vector** | PostgreSQL | PostgreSQL (BSD-like) | System of record; gate, versioning, RLS |
| | pgvector (HNSW) | PostgreSQL | In-database vector search, ACID with relational data |
| | BGE-M3 embeddings | MIT | Self-hosted multilingual (JA↔EN) dense+sparse embeddings |
| **Ingestion & parsing** | IBM Docling | MIT | Layout/table-preserving document parsing (primary) |
| | Granite-Docling-258M | Apache-2.0 | Compact VLM that powers Docling's end-to-end conversion |
| | Unstructured.io | Apache-2.0 | Fallback document partitioner |
| | PaddleOCR (PP-OCRv5) | Apache-2.0 | OCR for scans; strong Japanese, CPU-friendly |
| | gpt-5-mini vision / VLMs | Proprietary / varies | Extract UI elements + intent from mockups |
| | WhisperX + Pyannote | **BSD-2** / MIT (+CC-BY model weights) | Audio → diarized, word-timestamped transcript |
| **Graph & viz** | NetworkX + **graspologic** Leiden | BSD-3 / **MIT** | In-memory graph build + community detection |
| | Sigma.js 3.x + graphology | MIT | WebGL rendering of 10k+ node cluster graphs |
| **Serving & infra** | FastMCP | MIT (SDK; spec Apache-2.0) | MCP server mounted on FastAPI |
| | **SAQ** + Redis | MIT / BSD-3 (Redis 7.2) | Async job queue for LLM/IO-bound passes |
| | Docker Compose | Apache-2.0 | Single-host self-host deployment |
| **Frontend** | Next.js + React + shadcn/ui + Tailwind | MIT | Review queue, dashboard, graph viz UI |

License posture: every production-path dependency is permissive (MIT / Apache-2.0 / BSD /
PostgreSQL). The only copyleft risk is the **Leiden community-detection backend** (`igraph` is
GPL-2+) — see that section for the compliant route.

---

# LLM & structured output

## gpt-5-mini behind a provider-agnostic `LLMClient`

**What it is.** `gpt-5-mini` is OpenAI's smaller, cheaper sibling to GPT-5 — a multimodal
(text + image input) model tuned for well-defined, precisely-prompted tasks. Per OpenAI's API
docs it was released **2025-08-07**, exposes a **400K-token context window**, and supports
**Structured Outputs**, function/tool calling, and vision. Indicative pricing is **$0.125 / 1M
input tokens** and **$1.00 / 1M output tokens** — roughly an order of magnitude cheaper than
full GPT-5, which is the point: the pipeline makes many extraction/classification/adjudication
calls, and most do not need frontier reasoning.

**Role.** The default model for every LLM stage: requirement extraction (prose → EARS +
user-story + acceptance criteria), change-detection rationales, quality/readiness review,
conflict adjudication, shared-component co-reference, intent/direction synthesis, and
clarification-question drafting. Crucially it sits **behind an `LLMClient` interface** with
methods like `extract()`, `classify()`, `adjudicate()`, `draft()` that take a prompt + a
Pydantic `response_model` and return a validated object. Provider adapters (OpenAI default;
Anthropic Claude) live behind that interface so an operator can switch **provider + model per
project via config, with no pipeline code change**. The abstraction also centralizes
prompt-caching keys, retries, timeouts, and token accounting, and is where cost controls live:
prompt caching on static prompt heads (up to ~90% input savings) and Batch/Flex tier (~50% off)
for non-urgent nightly lint/conflict/clustering passes.

**License.** Proprietary, cloud API only — consistent with the plan's explicit decision that
**on-prem inference is out of scope**. This is the one non-self-hostable component, and it is
deliberately isolated behind `LLMClient` so the rest of the stack stays self-hostable and so
the proprietary dependency is swappable.

**Alternatives considered.** Anthropic Claude (first-class alternate adapter, via tool-use for
structured output); any other provider Instructor supports. Self-hosted open models are
explicitly out of scope for v1.

> **Verification notes.** `gpt-5-mini` is **confirmed real** in OpenAI's June-2026 API docs
> (model page, pricing, 400K context, structured outputs, vision) — the plan's central model
> claim holds. Note the model line has since moved on (e.g. `gpt-5.4-mini`, and GPT-5.5 in
> Apr 2026); since selection is per-project config, treat `gpt-5-mini` as the default and pin
> the exact snapshot at deploy time. "gpt-5-mini vision" is a real capability (image input is
> supported), so a separate VLM is only needed if you choose a non-multimodal model.

## Instructor

**What it is.** A library for extracting **structured, validated** data from LLMs: you declare
a Pydantic model as the output schema and Instructor handles schema injection, parsing,
validation, and **automatic retry** when validation fails. Verified facts (June 2026): **MIT
license**, last released **2026-01-29**, and it supports **15+ providers with the same code**,
explicitly including **OpenAI and Anthropic** — exactly the two adapters the plan needs.

**Role.** The backbone of the `LLMClient`'s structured-output guarantee. On OpenAI it layers
validation-retry on top of native **Structured Outputs** (`json_schema`, strict mode) for
~100% schema compliance; on Anthropic it maps onto tool-use. Because it is provider-agnostic
and Pydantic-native, it is the single mechanism that lets every pipeline stage return a typed,
validated domain object regardless of provider.

**License.** **MIT** — fully permissive, production-path safe.

**Alternatives considered.** Raw OpenAI Structured Outputs alone (no retry/validation ergonomics
across providers); Pydantic AI (heavier — chosen only if the pipeline grows into agents);
hand-rolled JSON parsing (rejected — brittle).

## Pydantic AI

**What it is.** An **MIT-licensed** agent framework from Pydantic Services Inc. (the team behind
Pydantic and Logfire). Core primitives: `Agent` (LLM + system prompt + typed deps + typed
output + tools), typed `Tool` functions, an `output_type` Pydantic model the result must
conform to, and a provider-neutral `Model` abstraction. It reached **v1 (Apr 2026)** and ships
as `pydantic-ai` / `pydantic-ai-slim`.

**Role.** Held in reserve. The plan's pipeline is **mostly sequential**, so the default
orchestration is "plain provider SDK + own pipeline code" to keep control and avoid framework
lock-in. Pydantic AI is the chosen upgrade path **if** the system later needs built-in agent
loops, tool orchestration, or tracing — its provider-neutral `Model` and typed-output design
align with the `LLMClient`/Pydantic-everywhere architecture.

**License.** **MIT** — production-path safe.

**Alternatives considered.** LangChain / LangGraph (rejected — heavier, lock-in); plain SDK +
custom code (the current default).

## FastAPI + Pydantic v2

**What it is.** FastAPI is a modern async Python web framework built on standard type hints;
Pydantic v2 is its validation/serialization layer, rewritten with a **Rust core
(`pydantic-core`)** that is roughly 5–50× faster than v1. Verified (June 2026): FastAPI at
**v0.136.x** requiring **Pydantic ≥2.7**; both are widely used in production.

**Role.** The core API service and the spine of the whole design's "Pydantic models = domain
model = LLM schemas" principle — the same models define the REST contract, the database-facing
domain objects, and the LLM `response_model`s. Async fits a workload dominated by concurrent
LLM/IO calls. FastAPI also **hosts the FastMCP server** (one process serves REST at `/api` and
MCP at `/mcp`).

**License.** **MIT** (both FastAPI and Pydantic). Production-path safe.

**Alternatives considered.** Django/DRF (sync-first, heavier ORM coupling); Flask (no native
async or type-driven validation); Litestar (smaller ecosystem).

---

# Data & vector

## PostgreSQL

**What it is.** The mature open-source relational database, under the permissive
**PostgreSQL License** (a BSD/MIT-style license).

**Role.** The **single system of record**. The plan deliberately makes Postgres enforce the
hard invariants in code, not convention: the requirement state machine and the readiness +
conflict **gate** ("vague ≠ buildable"), append-only **versioning** ("nothing is lost"), the
many-to-many **traceability/requirement graph** as first-class edges, the event/audit log, and
**multi-tenancy via per-`project_id` scoping + optional Row-Level Security**. Read-only exports
(markdown / ReqIF / HTML matrix) are generated artifacts, not the truth.

**License.** **PostgreSQL License (BSD-like)** — production-path safe; self-hostable.

**Alternatives considered.** None seriously — the design leans on Postgres-specific features
(RLS, pgvector, JSON, transactional integrity across relational + vector data).

## pgvector (HNSW)

**What it is.** A Postgres extension adding a `vector` type and ANN indexes (IVFFlat and
**HNSW**), under the **PostgreSQL License**. Verified (June 2026): current release **0.8.2**
(security fix CVE-2026-3172 for parallel HNSW builds — pin ≥0.8.2). HNSW gives better
speed/recall than IVFFlat at the cost of slower builds and more memory; recent versions add
`halfvec`, `sparsevec`, and binary-vector indexing.

**Role.** Stores BGE-M3 embeddings **in the same Postgres** as the relational data, so semantic
change detection (cosine vs baseline), conflict candidate-pairing, and shared-component
co-reference all run with **ACID consistency against the requirements they describe** — no
separate vector DB to operate. The plan rates this sufficient to ~100M vectors.

**License.** **PostgreSQL License** — production-path safe.

**Alternatives considered.** **Qdrant** (Apache-2.0) — the documented migration target if scale
or hybrid-search latency demands a dedicated engine; Pinecone/Weaviate (rejected — external
service / operational split). `sparsevec` support also keeps BGE-M3's sparse output usable
in-database.

## BGE-M3 embeddings

**What it is.** BAAI's multilingual embedding model that emits **dense, sparse (lexical), and
multi-vector/ColBERT** representations from one model, supports **100+ languages** and up to
**8192 tokens**. Verified (June 2026): **MIT license**, available on Hugging Face
(`BAAI/bge-m3`) and Ollama, self-hostable on CPU or GPU.

**Role.** The cross-lingual semantic backbone. The plan's hardest requirement is that a
Japanese requirement and its English restatement **match as the same meaning** for change /
conflict / duplicate / shared-component detection — BGE-M3's strong JA↔EN cross-lingual
embeddings deliver that, and its dense+sparse output enables hybrid search via pgvector. Runs as
a dedicated embeddings service in the Compose stack.

**License.** **MIT** — production-path safe; self-hostable (no API dependency).

**Alternatives considered.** **Jina v3** (watch its CC-BY-NC non-commercial terms — would
violate the production-path license rule); **Cohere multilingual** (API, not self-hosted);
**OpenAI embeddings** explicitly avoided — weaker on non-English, which defeats the multilingual
mandate.

---

# Ingestion & parsing

## IBM Docling + Granite-Docling-258M

**What it is.** Docling is IBM's open-source document-conversion toolkit that preserves
**layout, tables, equations, lists, and reading order** when converting PDF/DOCX/etc. to
machine-readable form. Its engine is **Granite-Docling-258M**, an ultra-compact
vision-language model. Verified (June 2026): the Docling repos are **MIT**, while the
Granite-Docling-258M model weights are **Apache-2.0**. Early-2026 developments: the project was
donated to the **Linux Foundation's Agentic AI Foundation**, a Red Hat/OpenShift operator
shipped, and the **Heron layout model** (Dec 2025) improved PDF speed.

**Role.** The **primary** ingestion parser — turns client PDFs/DOCX/HTML into normalized text +
preserved tables with **source spans** so every extracted requirement is citable. Pairs with
the vision pass for mockups (Docling handles structured/tabular content; the VLM handles UI
intent).

**License.** **MIT (toolkit) / Apache-2.0 (model)** — both production-path safe, self-hostable.

**Alternatives considered.** **PyMuPDF — explicitly avoided (AGPL)**, a hard copyleft violation
of the production-path rule. **LlamaParse** avoided (API cost + lock-in). Unstructured.io kept as
fallback (below).

## Unstructured.io

**What it is.** An open-source ETL/partitioning library that segments PDFs, HTML, Word, PPT,
images, and more into semantic elements (titles, lists, tables) rather than fixed character
chunks. Verified (June 2026): **Apache-2.0**, actively maintained (release **0.23.1**,
2026-06-11).

**Role.** The **fallback** parser for formats or edge cases where Docling underperforms, and for
its broad format coverage and semantic-element chunking (which suits the plan's
"chunk semantically, not by fixed tokens" requirement).

**License.** **Apache-2.0** — production-path safe.

**Alternatives considered.** Used itself as the alternative to Docling. (Its hosted Platform
product is separate and not required.)

## PaddleOCR (PP-OCRv5)

**What it is.** PaddlePaddle's OCR/document-parsing toolkit. Verified (June 2026):
**Apache-2.0**; **PP-OCRv5** unifies recognition of Simplified/Traditional Chinese, Pinyin,
**English, and Japanese in a single model**, with multilingual coverage across ~100+ languages;
the toolkit is actively maintained (PaddleOCR 3.4.0, 2026-01-29).

**Role.** OCR fallback for **scanned/image-only documents**. Its strong **Japanese** recognition
and CPU-friendliness directly serve the JA-primary, self-hosted mandate; runs inside the arq
worker image.

**License.** **Apache-2.0** — production-path safe; self-hostable.

**Alternatives considered.** Tesseract (weaker on Japanese layout/quality); cloud OCR APIs
(rejected — external dependency, not self-hosted).

## gpt-5-mini vision / VLMs

**What it is.** A vision-language pass over mockups and design images. The default reuses
**gpt-5-mini's image input** (confirmed multimodal); a separate self-hosted VLM is the fallback
if a chosen provider model is text-only.

**Role.** Extract **UI elements, labels, and design intent** from mockups/screenshots so visual
artifacts produce requirements too — paired with Docling, which handles any structured/tabular
content in the same image. The vision pass is **language-aware** for mixed-language mockups.

**License.** Proprietary if using gpt-5-mini vision; **varies** for a self-hosted VLM
(Granite-Docling itself, Apache-2.0, is an in-stack option for document-style images).

**Alternatives considered.** Anthropic Claude vision (alternate adapter); open VLMs (e.g.
Granite-Docling, Qwen-VL-class models) for fully self-hosted operation.

## WhisperX + Pyannote

**What it is.** WhisperX = faster-whisper ASR + wav2vec2 **forced alignment** (word-level
timestamps) + **Pyannote** speaker **diarization**, in one pipeline.

**Role.** The **audio** path for meeting recordings: produce a diarized, word-timestamped
transcript, which then flows into the LLM transcript segmentation / "decisions & action items"
extraction pass. The plan correctly notes ASR is **skipped entirely when input is already
text** — this only runs for audio input.

**License.** Mixed, and **not as the plan states**:
- **WhisperX itself is BSD-2-Clause** (the plan lists "MIT").
- Pyannote's pipeline code is **MIT**, but its **diarization model weights** require accepting
  a license on Hugging Face (the community diarization model is **CC-BY-4.0**) and a HF token.

All are permissive enough for the production path, but the **model-weight license acceptance +
HF token are an operational gate** to plan for in the worker image / deployment.

> **Verification notes.** The plan's "MIT" label for this row is **inaccurate**: WhisperX is
> **BSD-2**, and Pyannote diarization needs **CC-BY-4.0 model weights gated behind a HF token
> acceptance**. No license blocks production use, but treat the HF token/license-acceptance step
> as a deployment prerequisite, and update the stated license.

---

# Graph & viz

## NetworkX + Leiden community detection

**What it is.** NetworkX is the **BSD-3** Python graph library; **Leiden** is the
community-detection algorithm (an improvement on Louvain that guarantees well-connected
clusters).

**Role.** The plan keeps the requirement graph's edges **in Postgres** (`RequirementLink`,
`ClusterTag`), loads them into NetworkX in memory, runs **Leiden** to produce communities/
clusters, and caches results back to Postgres for the UI and MCP `get_requirement_graph` slices.
No graph database is needed at this scale.

**License.** **NetworkX is BSD-3** (safe). The **Leiden backend is the catch:**
- NetworkX 3.6's built-in `leiden_communities` is a **dispatch-only stub** — it has no default
  implementation and raises unless an installable backend (e.g. **`cugraph`**, Apache-2.0, GPU)
  is present. Do not rely on it out of the box.
- The common CPU route, **`leidenalg`, is built on `igraph`, which is GPL-2-or-later** —
  **copyleft, and a direct conflict with the plan's "no GPL in the production path" rule.**

**Decision — use `graspologic` (MIT).** `graspologic.partition.leiden()` is a **native Rust
Leiden** (the `graspologic-native` core, ported from the **CWTS `networkanalysis`** reference —
the Leiden authors' own code — *not* a wrapper around GPL `leidenalg`/`igraph`). It is the same
Leiden engine Microsoft GraphRAG uses, is **MIT-licensed** and actively maintained
(`graspologic-native` v1.3.1, Jun 2026), runs **CPU-only** at this scale, ships prebuilt wheels,
and ingests the existing NetworkX graph directly — so it delivers **real Leiden quality**
(well-connected communities, the whole reason Leiden was chosen) with no GPL anywhere in the
chain. See [decisions.md](decisions.md#1-community-detection-backend).

**Fallback — NetworkX `louvain_communities` (BSD-3).** Already a dependency, zero new install;
accept that Louvain can occasionally yield internally-disconnected communities and is marginally
lower quality than Leiden.

**Do not** add `cdlib` for Leiden — its `cdlib.algorithms.leiden` path pulls in GPL
`leidenalg`+igraph, reintroducing the copyleft you're avoiding (cdlib's *other* algorithms are
BSD-2 clean, but there's no reason to take it on here). `cugraph` is license-clean (Apache-2.0)
but its GPU dependency is over-engineering for a few-thousand-node graph.

> **Resolved.** The plan listed this row as "BSD-3 / MIT" but the standard Leiden path
> (`leidenalg` → `igraph`) is GPL-2+. **Resolution: `graspologic` (MIT) for Leiden, NetworkX
> `louvain_communities` (BSD-3) as fallback.**

## Sigma.js 3.x + graphology

**What it is.** Sigma.js is a **WebGL** graph-rendering library (handles **thousands of nodes/
edges** far faster than Canvas/SVG), built on **graphology**, a graph data-structure/algorithms
library (includes `graphology-communities-louvain`, `forceatlas2`). Verified (June 2026): both
are **MIT**, actively maintained (current major line is v3+).

**Role.** Renders the interactive requirement graph in the frontend — clusters, shared
components, and the intent→goal→feature→requirement roll-up — with cluster layouts (ForceAtlas2)
and Louvain coloring computed client-side via graphology. The plan also reuses the existing
**graphify** approach for HTML/JSON export views.

**License.** **MIT** — production-path safe.

**Alternatives considered.** **D3** — the plan says "avoid D3 (GPL-3)", but **that rationale is
factually wrong: D3 is permissively licensed (ISC since v7, BSD-3 before).** D3 was reasonably
set aside for **performance** reasons (SVG/Canvas doesn't scale to 10k+ nodes like Sigma's
WebGL), **not** license — correct the stated reason. Cytoscape.js and vis-network are other
permissive options.

> **Verification notes.** The plan's parenthetical "Avoid D3 (GPL-3)" is **incorrect** — D3 is
> **ISC/BSD-3, fully permissive**. Sigma.js remains the right choice on **WebGL performance**
> grounds; just fix the license claim about D3.

---

# Serving & infra

## FastMCP

**What it is.** The high-level, decorator-based server framework for the **Model Context
Protocol**, bundled into the official MCP Python SDK (`mcp`). Verified (June 2026): official
SDK around **v1.27**; the spec/SDKs are **Apache-2.0** and the standalone FastMCP project is
MIT — permissive either way. Supports **stdio**, SSE (legacy), and **Streamable-HTTP**
(recommended for production).

**Role.** Exposes the live requirements to developer tooling (Claude Code / any MCP client) via
tools — `search_requirements`, `get_requirement`, `check_code_against_requirement`,
`get_project_progress`, `find_shared_components`/`get_component_consumers`, `get_project_intent`,
`check_alignment`, `get_requirement_graph`, etc. — and read-only resources. It is **mounted on
the same FastAPI process** at `/mcp` (Streamable-HTTP for shared/remote; stdio for local dev),
so one service serves both REST and MCP. Server-side input validation, list-tool pagination,
and per-call audit logging are required.

**License.** **MIT / Apache-2.0** — production-path safe.

**Alternatives considered.** FastAPI-MCP (auto-derives MCP from existing routes — less control
over tool shape); raw MCP SDK without FastMCP (more boilerplate).

## SAQ + Redis *(replaces arq)*

**What it is.** **SAQ (Simple Async Queue)** is an **asyncio-native** job queue, explicitly built
as an improvement on arq. **Redis** is the in-memory data store used as the broker (SAQ can also
use **Postgres**). Verified (June 2026): SAQ is **MIT**, actively maintained; Redis **7.2** is the
last **BSD-3** release before Redis relicensed later versions, so the plan correctly pins
**`redis:7.2-alpine`** to stay BSD.

**Why the change from the plan's `arq`.** arq is **MIT and still works**, but its repo is in
**maintenance-only mode** (stated in its README, no new feature work) and is **Redis-only and
polling-based**. For a system designed to fan out many concurrent LLM/IO jobs, founding it on a
frozen dependency is a needless liability. **SAQ is a near 1:1 conceptual swap** — async-native,
MIT, actively developed, **push-based** (lower latency than arq's polling), supports **both Redis
and Postgres** (fits the existing stack either way), and ships a **built-in monitoring web UI**.
See [decisions.md](decisions.md#2-async-job-queue).

**Role.** Runs all the heavy, IO/LLM-bound work off the request path: ingestion/parse/OCR/ASR,
embedding, extraction, and the nightly intelligence passes (change, quality, conflict,
shared-component, intent, clarify). asyncio fits a workload that is mostly concurrent LLM/network
calls — Celery, by contrast, has no native asyncio worker even in 2026.

**License.** **SAQ MIT / Redis 7.2 BSD-3** — production-path safe (the **7.2 pin** is
load-bearing for licensing).

**Alternatives considered.** **Taskiq** (MIT, async-native, FastAPI-idiomatic DI, pluggable
brokers — the fallback if a richer framework is wanted); **Procrastinate** (MIT, Postgres-only —
lets you drop Redis, but watch Postgres throughput under heavy fan-out); **arq** (MIT but frozen);
**Celery** (BSD-3 but sync-first, poor async fit); **RQ** (BSD-3 but sync). **Dramatiq is
disqualified — LGPLv3+ copyleft**, violating the no-copyleft rule.

> **Resolved.** The plan's `arq` is maintenance-only as of 2026. **Resolution: switch to SAQ
> (MIT, async, push-based, Redis *or* Postgres).** Keep the queue interface thin regardless. The
> **`redis:7.2-alpine` pin remains required** to retain BSD-3 — don't let it drift.

## Docker Compose

**What it is.** The multi-container orchestration tool. Verified (June 2026): the
**`docker/compose` source is Apache-2.0** (note: distributed binaries carry the separate Docker
license — a known repo inconsistency, but the source is Apache-2.0).

**Role.** Single-host self-hosted deployment of the whole stack behind nginx/TLS: frontend
(`/`), FastAPI+FastMCP (`/api`, `/mcp`), Postgres+pgvector (**internal network only, not
exposed**), Redis, arq worker(s), the BGE-M3 embeddings service, and OCR/parse libs in the
worker image — with healthchecks and `.env` secrets. K8s is a later option.

**License.** **Apache-2.0** (source) — production-path safe.

**Alternatives considered.** Kubernetes (deferred — overkill for single-host v1); bare
`docker run`/scripts (no declarative topology).

---

# Frontend

## Next.js + React + shadcn/ui + Tailwind

**What it is.** Next.js (React framework), React, **shadcn/ui** (copy-in Radix-based components,
not an installed dependency), and **Tailwind CSS** for styling. Verified (June 2026): all
**MIT**; the current ecosystem is **React 19 + Tailwind v4 + Next.js 15/16**.

**Role.** The first-class web app: project switcher, source upload, the **batch review queue**
(the human-in-the-loop heart), progress/intent dashboard, traceability matrix, the interactive
**graph visualization** (hosting Sigma.js), and the **output-language selector**. shadcn/ui's
copy-in model means components are owned and modifiable — good for a bespoke review UI.

**License.** **MIT** across the board — production-path safe.

**Alternatives considered.** **SvelteKit** — the plan's noted alternative if a perf-critical
rewrite is ever warranted; chosen against for now on **ecosystem size** (largest component/graph
tooling). Plain React SPA (loses SSR/routing/structure Next.js provides).

---

## Cross-cutting license summary

- **Production path is clean of strong copyleft** after resolving the flagged items:
  1. **Leiden:** use **`graspologic` (MIT)** native Leiden — *not* `leidenalg`/`igraph` (GPL-2+).
     Fallback: NetworkX `louvain_communities` (BSD-3).
  2. **Async queue:** use **SAQ (MIT)** instead of the maintenance-only `arq`. **Dramatiq is
     out — LGPLv3+.**
  3. **PyMuPDF (AGPL) stays out** — Docling/Unstructured cover parsing.
- **Pinned for licensing:** `redis:7.2-alpine` (BSD-3).
- **Gated model weights (operational, not blocking):** Pyannote diarization (CC-BY-4.0 + HF
  token).
- **Corrected from the plan:** WhisperX is **BSD-2** (not MIT, still permissive — no change
  needed); **D3 is permissive (ISC/BSD-3), not GPL-3** — Sigma.js is kept on performance grounds,
  not license.
- **See [decisions.md](decisions.md)** for the full rationale on the four resolved items.
- **Sole proprietary dependency:** the LLM API (gpt-5-mini / Claude), deliberately isolated
  behind `LLMClient`; everything else is self-hostable.
