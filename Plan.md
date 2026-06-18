# Refined Concept: AI Requirements Manager ("Virtual PM")

## Context

A development team receives client input continuously and in many forms — PDFs, Word/HTML
docs, plain text, markdown, design mockups/images, and meeting transcripts. Today a human
project manager has to read all of it, figure out what's a **new** requirement vs. a **change**
to an existing one, notice when a feature is **under-specified** or **contradicts** something
agreed earlier, and chase the client for clarification. This is slow, error-prone, and the
"why did this requirement change" trail is easily lost.

This tool automates that PM role. It ingests any client artifact, extracts atomic requirements,
detects what is **new / changed / unchanged / removed** against the current agreed baseline,
flags **ambiguity and conflicts** for a human to verify, and auto-drafts **clarification
questions**. A human stays in the loop as the approver — the AI proposes, the human commits.
A companion **MCP server** lets developers (in Claude Code / any MCP client) point at code and
ask "does this meet the client's requirements, what needs to change, and how far along is the
project?"

This document is the refined product description and architecture. **No code is written yet.**

---

## Refined product description (the elevator version)

> **An AI project manager that reads everything a client sends — documents, mockups, meeting
> transcripts — and keeps a single, always-current, traceable record of what the team has
> agreed to build. It automatically distinguishes new requirements from changes, detects vague
> or conflicting requirements before they reach a developer, and asks the client the right
> clarifying questions. Through an MCP server, developers verify their code against the live
> requirements and see real project progress without leaving their editor.**

### What it does, precisely

1. **Understand intent & direction.** Beyond individual requirements, the system builds and
   maintains a model of **what the client is ultimately trying to build** (product vision, goals,
   the features that serve them) and tracks **where development is heading over time** — the
   trajectory of decisions across all client input. It can answer "what does the client want?"
   and "is what we're building still aligned with that?", and flag **drift** when new
   requirements or actual code pull away from the stated intent.
2. **Ingest anything.** Accept PDF, DOCX, HTML, TXT, MD, images/mockups, and meeting
   transcripts. Normalize each into structured text + extracted visual/table content, with the
   original kept as the cited source.
3. **Extract atomic requirements, anchored to goals.** Turn prose into discrete, testable
   requirement statements (EARS-style "the system shall…" + a user-story / acceptance-criteria
   view), each linked back to the exact source span **and** to the higher-level goal/feature it
   serves — so every requirement traces both down to code and up to client intent.
4. **Detect change semantically.** Compare newly extracted requirements against the current
   baseline by **meaning, not text**, and classify each as **New**, **Changed** (with a
   before/after diff), **Unchanged**, or **Removed** — and note when a change shifts the overall
   direction, not just one requirement.
5. **Score quality / readiness.** Lint every requirement for ambiguity and incompleteness
   (requirements-smells + INVEST), producing a "ready to build / needs detail / vague" verdict.
6. **Detect conflicts.** Find requirements that contradict each other (including a new one that
   conflicts with an already-agreed one, or with the stated product direction) and surface the
   pair with an explanation.
7. **Always clarify the vague.** **Any** requirement scored vague/incomplete — or any detected
   conflict, or any gap between intent and detail — automatically produces precise, client-ready
   **clarification questions**. A vague requirement is never silently passed downstream: it is
   either clarified by the client or it stays blocked. Questions are tracked until answered and
   the answers fold back into the baseline.
8. **Human verification gate.** Anything that is a change, vague, or conflicting is routed to a
   human reviewer who **approves, edits, or rejects** before it becomes part of the agreed
   baseline. Nothing auto-commits.
9. **Cluster multi-dimensionally & flag shared components.** Requirements are not a strict tree.
   A large requirement nests inner requirements, **and** the same underlying element can belong
   to many requirements at once (e.g. *"user's last purchase"* shown both in the user-profile
   requirement and in the purchase-list requirement). The system models this as a **graph**,
   clusters it along multiple dimensions (by goal/feature, by data entity, by screen, by shared
   component, by source), and **detects & flags shared components** — the same data/logic/UI
   element referenced from multiple places — so the team builds it once and knows every consumer
   a change will ripple to.
10. **Visualize the graph meaningfully.** Render the requirement graph (and its detected
    clusters / shared components / intent→goal→feature→requirement roll-up) as interactive,
    readable visualizations — not a wall of nodes. Reuses the existing **graphify** approach
    (knowledge graph → community detection → HTML/JSON) so shared components and clusters are
    visible at a glance.
11. **Expose to developers via MCP.** Developers query the live requirements *and the project
    direction* from their editor, check code against a requirement, find which components are
    shared, and read real progress — including how far each goal is from done and whether their
    work aligns with client intent.

### Cross-cutting principle: multilingual by design

The system is **multilingual end-to-end**, not English-only with translation bolted on. Client
artifacts arrive in different languages (and often mixed within one document — e.g. Japanese prose
with English identifiers). Concretely:

- **Ingestion & extraction** handle any source language; OCR and the vision pass are
  language-aware.
- **Embeddings** use a **multilingual model** so semantic change/conflict/shared-component
  detection works *across* languages — a requirement written in Japanese and its English
  restatement must match.
- **Requirements** store the original-language text **and** renderings per language, so the
  source is preserved for citation while the team reads a consistent view.
- **Output language is user-selected.** A reader chooses which language to view requirements,
  summaries, and reports in; the system renders/translates on demand into that language.
- **Clarification questions** are generated in the **client's language** (and optionally
  mirrored in the team's language); answers are understood regardless of language.
- **UI** is localizable; per-project default language is configurable.

### Cross-cutting principle: multi-project & any starting state

- **Multi-project / multi-tenant.** The tool hosts **many projects** at once, each isolated
  (own requirements, sources, intent, LLM-provider config, and members). Enforced with
  per-tenant scoping + Postgres Row-Level Security.
- **Start from any state.** A project can begin:
  - **From scratch** — no documents yet; requirements accrue as client input arrives.
  - **From an existing corpus** — the client already handed over some, or a large, document
    set. A **bootstrap ingestion** run extracts the full baseline at once, then **batch
    approval** lets the team accept it in one pass. After bootstrap, ongoing input flows through
    the normal change-detection pipeline.
  - **Anywhere in between** — partial docs now, more later; the system always reconciles new
    input against whatever baseline currently exists.

### Explicit non-goals (for v1)

- Not a general issue tracker / sprint board (it complements one; it can sync to GitLab/Jira).
- Not a code generator. It verifies code against requirements; it doesn't write the feature.
- The AI never finalizes a requirement change unilaterally — human approval is mandatory.

---

## Core concepts & data model (greenfield)

| Entity | Purpose | Key fields |
|---|---|---|
| **ProjectIntent** | The living model of *what the client wants to build* | id, vision_summary, current_direction (narrative), confidence, updated_at |
| **Goal** | A client objective / outcome the product serves | id, intent_id, title, description, priority, status, source_evidence[] |
| **Feature** | A capability under a Goal; groups requirements | id, goal_id, title, description, status, % complete |
| **DirectionEvent** | A point where the project's direction shifted | id, intent_id, summary, trigger_source_id, prev_direction, new_direction, created_at |
| **Source** | An ingested client artifact | id, type (pdf/docx/img/transcript/…), original blob, parsed text, received_at, channel |
| **Extraction** | One requirement candidate pulled from a Source | id, source_id, source_span (citation), raw_text, ears_text, user_story, acceptance_criteria, confidence |
| **Requirement** | An agreed/tracked requirement (the living record) | id (REQ-key), parent_req_id? (nesting), title, current_text (EARS), source_lang, canonical_lang, text_by_lang{}, status, readiness, current_version_id |
| **Component** | A shared element (data entity / UI element / logic unit) reused across requirements | id, kind (data/ui/logic/api), name, canonical_description, owner_feature_id? |
| **RequirementLink** | Many-to-many edge: requirement ↔ feature / component / requirement | id, from_req_id, target_type (feature/component/requirement), target_id, relation (implements/uses/shares/depends-on/duplicates) |
| **ClusterTag** | A dimension label for multi-dimensional clustering | id, requirement_id, dimension (goal/feature/data-entity/screen/component/source), value |
| **RequirementVersion** | Immutable snapshot — nothing is lost | id, requirement_id, text, author (ai/human), reason, created_at, supersedes_id |
| **ChangeProposal** | An AI-detected change awaiting human verdict | id, requirement_id?, kind (New/Changed/Removed), before, after, evidence (extraction_ids), diff, status (pending/approved/edited/rejected), reviewer, decided_at |
| **QualityFinding** | A smell/ambiguity/incompleteness hit | id, requirement_id, rule, severity, span, suggestion |
| **Conflict** | Two requirements that contradict | id, req_a, req_b, type, explanation, similarity, status (open/resolved) |
| **ClarificationQuestion** | A client-facing question | id, text, affects[], status (draft/sent/answered), answer_source_id |
| **TraceLink** | Requirement ↔ code/commit/test/issue | id, requirement_id, target_type, target_ref, created_by |

**The hierarchy (intent → code) is one dimension of a graph.** The primary roll-up is
`ProjectIntent → Goal → Feature → Requirement → TraceLink (code/commit/test)`, and requirements
can **nest** (`parent_req_id`) so a large requirement contains inner ones. But the real structure
is a **graph, not a tree**: via `RequirementLink` a requirement can attach to many features, use
many shared `Component`s, and depend on / duplicate other requirements (many-to-many). The tree
is just the view you get by following one relation. This is what lets the system answer
high-altitude questions ("what is the client building?", "is this feature on track?"),
low-altitude ones ("does this function meet REQ-x?"), and **cross-cutting** ones ("everything
that touches the *last-purchase* component") from the same graph. A **DirectionEvent** is logged
whenever incoming input meaningfully shifts the vision or goal set, giving a readable timeline of
*where the project has been heading and why*.

**Multi-dimensional clustering.** `ClusterTag` lets the same requirement sit in several clusters
at once — by goal, by feature, by data entity, by screen, by shared component, by source
document. So the corpus can be sliced/visualized along whichever dimension a question needs,
rather than one fixed taxonomy.

**State machine for a Requirement:** `Draft → (quality gate) → Ready | NeedsDetail | Vague`;
`Ready → InProgress → Done`. A requirement with an **open Conflict** or an **unanswered blocking
question** cannot enter `Ready`/`InProgress` — the "vague ≠ buildable" gate, enforced in code,
not by convention. Every transition is an event (audit trail).

**Source of truth:** Postgres (relational core + `pgvector` for embeddings). Postgres enforces
the gate, versioning, and traceability graph. Optional read-only exports (markdown / ReqIF /
HTML traceability matrix) are generated artifacts, not the truth.

---

## System architecture

```
                ┌───────────────────────────────────────────────┐
   Client docs  │  1. INGESTION                                 │
  (pdf/docx/    │  - format adapters → normalized text          │
   img/         │  - multimodal parse (layout, tables, OCR,     │
   transcript)  │    vision for mockups), transcript segmenter  │
                │  - chunk + embed → pgvector; keep source span │
                └───────────────┬───────────────────────────────┘
                                ▼
                ┌───────────────────────────────────────────────┐
                │  2. EXTRACTION (LLM)                          │
                │  - prose → atomic requirements                │
                │  - emit EARS + user story + acceptance crit.  │
                │  - cite exact source span                     │
                └───────────────┬───────────────────────────────┘
                                ▼
        ┌───────────────────────┴───────────────────────────────┐
        ▼                       ▼                       ▼
┌───────────────┐   ┌────────────────────┐   ┌────────────────────┐
│ 3a. CHANGE    │   │ 3b. QUALITY /      │   │ 3c. CONFLICT       │
│ DETECTION     │   │ READINESS          │   │ DETECTION          │
│ semantic diff │   │ smells + INVEST    │   │ embedding pair +   │
│ vs baseline → │   │ → ready / needs    │   │ NER overlap + LLM  │
│ New/Chg/Rm    │   │ detail / vague     │   │ adjudication       │
└───────┬───────┘   └─────────┬──────────┘   └─────────┬──────────┘
        └─────────────────────┼────────────────────────┘
                              ▼
                ┌───────────────────────────────────────────────┐
                │  4. HUMAN VERIFICATION (review queue)         │
                │  - approve / edit / reject ChangeProposals    │
                │  - resolve Conflicts                          │
                │  - approve auto-drafted ClarificationQuestions│
                │  AI proposes — human commits                  │
                └───────────────┬───────────────────────────────┘
                                ▼
                ┌───────────────────────────────────────────────┐
                │  5. CORE DOMAIN (FastAPI + Postgres/pgvector) │
                │  requirement state machine + readiness gate   │
                │  versioning · traceability graph · events     │
                └───┬───────────────────────┬───────────────────┘
                    ▼                       ▼
        ┌────────────────────┐   ┌────────────────────────────────┐
        │ 6. MCP SERVER      │   │ Web UI + integrations          │
        │ (FastMCP)          │   │ review queue, progress dash,   │
        │ tools+resources    │   │ GitLab/Jira sync, exports      │
        │ for developers     │   │ (markdown/ReqIF/HTML matrix)   │
        └────────────────────┘   └────────────────────────────────┘
```

### Component notes (grounded in research)

**1. Ingestion (multimodal).** Hybrid parse: layout-aware PDF/DOCX parsing that preserves
tables and structure, OCR fallback for scanned docs, and a vision model for mockups/images
(extract UI elements, labels, intent). Meeting transcripts get speaker/segment parsing and a
"decisions & action items" extraction pass. Everything is chunked semantically (not fixed
tokens), embedded into `pgvector`, and every chunk retains a back-pointer to its source span so
extracted requirements are **citable**. Language is detected per document/segment (mixed-language
docs supported); parsing, OCR, and the vision pass are language-aware.

**2. Extraction.** LLM (Claude) converts prose → atomic requirements, each emitted in **EARS**
syntax (Ubiquitous / State-driven / Event-driven / Unwanted-behavior / Optional patterns) plus a
**user-story + acceptance-criteria (Given/When/Then)** view for readability. Structured tool-use
output, validated against a schema. The same pass also tags each requirement with the **Goal /
Feature** it serves (creating new goals when input introduces a new objective).

**2b. Intent & direction synthesis.** A higher-altitude LLM pass maintains the `ProjectIntent`:
it reads the goal set + recent change history and produces a concise "what the client is
building" summary and a "current direction" narrative. When new input shifts that picture, it
emits a `DirectionEvent` and can raise a **drift alert** — e.g. a batch of changes quietly moving
the product away from a stated goal, or code (via MCP trace links) implementing something no goal
covers. This is what turns the tool from a requirements list into a *project-direction radar*.

**3a. Change detection (semantic diff).** Embed each new extraction; cosine-match against
baseline requirement embeddings. Buckets: `>~0.95` Unchanged, `~0.7–0.95` Changed (LLM produces a
before/after rationale), no match New, baseline-with-no-match Removed. Produces `ChangeProposal`s.

**3b. Quality / readiness.** Composite linter: requirements-smells (subjective / ambiguous /
non-verifiable / negative / vague / optionality), INVEST checks, and an LLM reviewer for the
subjective dimensions. Outputs a readiness verdict + specific spans + rewrite suggestions. This
is the automated, generalized version of a "definition of ready."

**3c. Conflict detection.** Two-phase: (1) candidate pairs via embedding similarity + named-
entity overlap; (2) LLM adjudication classifying the contradiction type and explaining it.
Always run a new/changed requirement against the agreed baseline, not just within a batch.

**3d. Shared-component detection & clustering.** Extract the entities/UI elements/logic each
requirement references (NER + LLM), then resolve co-references across requirements via embedding
similarity to identify when **the same component is used in multiple places** (the *last-purchase
shown in profile and in purchase-list* case). Promote it to a `Component`, link every consumer
(`uses`/`shares`), and **flag it as shared** so it's built once and so a change shows its full
blast radius. The graph is then clustered multi-dimensionally (community detection over the
`RequirementLink` graph + `ClusterTag` facets) to produce the views the UI renders.

**4. Human verification.** A review queue is the heart of the human-in-the-loop. Reviewers see
the proposal, the cited source, the diff, quality findings, and any conflicts, then approve /
edit / reject. Approval writes a new immutable `RequirementVersion`; nothing else mutates the
baseline. **Batch approval** is the primary workflow: a whole document's worth of proposals can be
reviewed and approved/rejected together (with per-item override), rather than one-by-one — so
onboarding a large existing spec is fast.

**5. Core domain.** FastAPI service over Postgres. Enforces the readiness/conflict gate as a
state-machine guard, keeps the append-only version history ("nothing is lost"), and maintains the
traceability graph as first-class edges.

**6. MCP server (FastMCP, Python).** Exposes the live requirements to developer tooling:
- **Tools:** `search_requirements`, `get_requirement`, `check_code_against_requirement`,
  `list_open_questions`, `list_blocked_requirements`, `get_project_progress`,
  `link_commit_to_requirement`, `get_requirement_history`, `get_project_intent` (what the client
  wants + current direction), `get_goal_progress` (per-goal/feature completion),
  `check_alignment` (does this work align with client intent, or is it drift?),
  `find_shared_components` / `get_component_consumers` (what reuses this element + change blast
  radius), `get_requirement_graph` (a cluster/dimension slice for the editor).
- **Resources:** read-only views of the requirements corpus and the traceability matrix.
- Transport: stdio for local dev, streamable-HTTP for shared/remote. Server-side input
  validation, pagination on list tools, audit-logging of every call.

---

## Full architecture & component stack (researched, June 2026)

All picks favor: **self-hostable, Python/FastAPI/Postgres-native, multilingual (Japanese↔English),
no GPL/copyleft in the production path.** Each row notes the license.

### Component selection

| Layer | Recommended | License | Why / alternatives |
|---|---|---|---|
| **LLM** | **`gpt-5-mini`** (default) behind a **provider-agnostic `LLMClient`** | Proprietary (API) | Default model is OpenAI `gpt-5-mini`; the `LLMClient` abstracts **provider (OpenAI / Anthropic Claude)** and model — switchable per project via config, no code change. Cloud only (no on-prem). See "LLM abstraction" below. |
| **Structured output** | **Instructor** (Pydantic + auto-retry) over OpenAI **Structured Outputs** (`json_schema`, strict) | MIT | 100% schema compliance via native strict mode; Instructor adds validation-retry. Pydantic AI if the pipeline grows into agents. |
| **LLM orchestration** | **Plain OpenAI SDK + own pipeline code** (optionally **Pydantic AI**) | MIT | Pipeline is mostly sequential; keep control, avoid LangChain lock-in. Pydantic AI (v1, Apr 2026) if we want built-in tracing/tools. |
| **Core API** | **FastAPI + Pydantic v2** | MIT | Async; Pydantic models = domain model = LLM schemas. |
| **Relational DB** | **PostgreSQL** | PostgreSQL (BSD-like) | System of record; enforces gate, versioning, RLS. |
| **Vector store** | **pgvector** (HNSW) in the same Postgres | PostgreSQL | Enough to ~100M vectors; ACID with the relational data, one DB to run. Migrate to **Qdrant** (Apache-2.0) only if scale/hybrid-latency demands. |
| **Embeddings** | **BGE-M3** (self-hosted; dense+sparse, 100+ langs, 8192 tok) | MIT | Best cross-lingual (JA↔EN), hybrid search. Alt: Jina v3 (watch CC-BY-NC), Cohere multilingual (API). Avoid OpenAI embeddings here (weaker non-English). |
| **Doc parsing** | **IBM Docling** (Granite-Docling) primary, **Unstructured.io** fallback | MIT / Apache-2.0 | Layout/table-preserving, self-hosted. Avoid PyMuPDF (AGPL) and LlamaParse (API-cost/lock-in). |
| **OCR** | **PaddleOCR** (PP-OCRv5) | Apache-2.0 | Excellent Japanese, CPU-friendly, self-hosted. |
| **Vision (mockups)** | **`gpt-5-mini` vision** (same LLM, if multimodal) else a VLM | Proprietary / varies | Extract UI elements + intent from mockups; pair with Docling for structured data. |
| **Transcripts** | text → LLM segmentation/decision-extraction; audio → **WhisperX** (+Pyannote diarization) | MIT | Skip ASR if input is already text. |
| **Graph + clustering** | edges in **Postgres** → load into **NetworkX 3.6+** → **Leiden** communities; cache back | BSD-3 / MIT | No graph-DB needed at our scale; Leiden > Louvain (well-connected clusters). Neo4j only if continuous GDS at scale. |
| **Graph viz** | **Sigma.js 3.x + graphology** (graphology-communities-louvain, forceatlas2) | MIT | WebGL, 10k+ nodes, cluster layouts. Reuse **graphify** for the HTML/JSON export view. Avoid D3 (GPL-3). |
| **MCP server** | **FastMCP** (official Python SDK), Streamable-HTTP mounted on FastAPI (stdio for local dev) | Apache-2.0 | One process serves REST + MCP; `claude mcp add --transport http …`. |
| **Async jobs** | **arq + Redis** (pin `redis:7.2-alpine` for BSD license) | MIT / BSD-3 | Async-native, ideal for many concurrent LLM/IO calls; Celery is sync-bound. |
| **Multi-tenancy** | Per-project scoping via `project_id` (Postgres RLS optional) | MIT | Projects isolated in the data model. **Auth deferred** — add FastAPI-Users (JWT) or Keycloak/OIDC later without reshaping the domain. |
| **Frontend** | **Next.js + React + shadcn/ui + Tailwind** | MIT | Review queue + dashboard + graph; largest ecosystem. SvelteKit if perf-critical. |
| **Notation / export** | **EARS** + user-story/Given-When-Then; **ReqIF** + markdown + HTML matrix export | n/a | Machine+human readable; interop with RM tools. |
| **Quality rules** | requirements-smells + INVEST linter (rules + LLM for subjective) | n/a | Automated readiness gate. |
| **Integrations** | *(deferred)* | n/a | Issue-tracker sync / JSON issue endpoint dropped for now; revisit with Jira/GitLab later. |
| **Deploy** | Docker Compose (FastAPI+MCP, Postgres/pgvector, Redis, arq worker, embeddings svc, frontend, nginx/TLS) | n/a | Single-host self-host; Postgres not exposed externally; healthchecks; K8s later. |

### LLM abstraction (provider-swappable)

The system must let an operator **change LLM provider and model** (OpenAI → Anthropic Claude →
others) without touching pipeline code. Design:

- A single **`LLMClient` interface** with methods like `extract()`, `classify()`, `adjudicate()`,
  `draft()` that take a prompt + a Pydantic `response_model` and return a validated object.
- **Provider adapters** behind it: an OpenAI adapter (default, `gpt-5-mini`) and an Anthropic
  adapter (Claude). Each maps the common structured-output call onto that provider's native
  mechanism (OpenAI Structured Outputs / Anthropic tool-use). **Instructor** supports both
  providers and is the likely backbone here. (On-prem inference is out of scope — cloud only.)
- **Per-project config** selects provider + model + credentials (different projects can run on
  different LLMs).
- Centralizes prompt-caching keys, retries, timeouts, and token accounting in one place.

Cost control (provider-dependent): **prompt caching** (static instructions/few-shots at prompt
head — up to ~90% input savings) on all calls; **Batch/Flex** (~50% off) for non-urgent bulk
passes (nightly lint/conflict/clustering); standard tier only for interactive requirement changes.

### End-to-end data flow

```
Client artifacts (PDF/DOCX/HTML/MD/img/transcript, any language)
        │  upload / email / Box / Slack connector
        ▼
[A] INGESTION (arq worker)
    Docling/Unstructured parse · PaddleOCR (scans) · gpt-5-mini vision (mockups)
    · WhisperX (audio) · language detect (per segment)
    → normalized text + tables + source spans
        ▼
[B] EMBED  BGE-M3 (dense+sparse) → pgvector            ──┐ (multilingual vector space)
        ▼                                                 │
[C] EXTRACT (gpt-5-mini + Instructor)                     │
    prose → atomic requirements (EARS + user story + AC)  │
    tag Goal/Feature · cite source span · store text_by_lang
        ▼                                                 │
[D] INTELLIGENCE PASSES (arq; pgvector + gpt-5-mini)    ◄─┘
    D1 change-detect  : cosine vs baseline → New/Changed/Unchanged/Removed
    D2 quality/readiness: smells + INVEST (+ gpt-5-mini) → ready/needs-detail/vague
    D3 conflict-detect: embedding pairs + NER + gpt-5-mini adjudication
    D4 shared-component: entity co-ref across reqs → Component + links (flag shared)
    D5 intent/direction: synthesize ProjectIntent + DirectionEvent + drift alerts
    D6 clarify: auto-draft client-language questions for vague/conflict/gaps
        ▼
[E] HUMAN VERIFICATION (Next.js review queue)
    approve / edit / reject ChangeProposals · resolve Conflicts · send Questions
    → on approve: write immutable RequirementVersion (nothing lost)
        ▼
[F] CORE DOMAIN (FastAPI + Postgres)
    state machine + readiness/conflict gate · versioning · traceability graph · events
        ▼                                   ▼
[G] GRAPH BUILD                     [H] MCP SERVER (FastMCP)
    Postgres edges → NetworkX           tools+resources for developers in-editor
    → Leiden clusters → cache           (search, check-code, progress, shared-components,
    → Sigma.js / graphify viz            intent, alignment)
                                    [I] EXPORTS: ReqIF / markdown / HTML matrix   (issue-tracker sync deferred)
```

### Deployment topology (Docker Compose)

```
nginx (TLS) ─┬─ /            → frontend (Next.js)
             ├─ /api         → FastAPI (REST)
             └─ /mcp         → FastAPI-mounted FastMCP (streamable-HTTP)

FastAPI ──> Postgres (+pgvector, RLS)      arq worker(s) ──> same Postgres + Redis
        ──> Redis (broker)                 embeddings service (BGE-M3, GPU/CPU)
        ──> OpenAI API (gpt-5-mini)        OCR/parse libs in worker image
Postgres: internal network only · healthchecks on pg/redis · secrets via .env
```

---

## Phased build roadmap (for when implementation starts)

1. **Core domain + DB + multi-tenancy.** Project/tenant model with RLS; Requirement / Version /
   ChangeProposal entities, state machine with the readiness+conflict gate, event log, REST API,
   provider-agnostic `LLMClient`. (Replaces ad-hoc tracking with enforced invariants.)
2. **Ingestion + extraction + bootstrap.** One format first (PDF), then DOCX/MD/HTML, then
   images, then transcripts. Output EARS + user-story requirements with source citations. Include
   **bootstrap mode** (ingest a large existing corpus in one batch).
3. **Intelligence passes.** Semantic change detection → quality/readiness linter → conflict
   detection → shared-component detection & multi-dimensional clustering → intent/direction
   synthesis → auto-drafted clarification questions.
4. **Frontend app (first-class deliverable).** Web UI for: project switcher, source upload,
   **batch review queue**, progress/intent dashboard, traceability matrix, interactive requirement
   **graph viz** (clusters & shared components), and **output-language selector**. Next.js +
   shadcn/ui.
5. **MCP server.** Developer tools/resources; wire `check_code_against_requirement`,
   `get_project_progress`, `find_shared_components`, `get_project_intent`/`check_alignment`.
6. **Exports.** ReqIF/markdown/HTML traceability exports, git commit/test linking.
   (Issue-tracker sync and auth deferred to a later phase.)

---

## Verification (how we'd prove it works end-to-end)

- **Ingestion:** feed a sample PDF, a DOCX, a mockup PNG, and a transcript; confirm each yields
  cited, structured requirements.
- **Change detection:** feed v1 then v2 of the same spec; confirm correct New/Changed/Unchanged/
  Removed classification with before/after diffs.
- **Quality gate:** feed a deliberately vague requirement; confirm it's flagged Vague with
  specific spans and a drafted clarification question, and that it cannot enter `Ready`.
- **Conflict:** introduce a contradicting requirement; confirm the pair is surfaced with an
  explanation and the gate blocks it.
- **Human loop:** approve/edit/reject in the queue; confirm an approval writes a new immutable
  version and the prior text is retained.
- **Shared components:** feed two requirements that reference the same element (e.g. last
  purchase in profile + in purchase list); confirm one `Component` is detected, both consumers
  linked, and it's flagged shared with a correct change blast-radius.
- **Clustering & viz:** confirm the corpus renders as a readable graph that can be re-sliced by
  dimension (goal / feature / data-entity / screen / component) with sensible clusters.
- **Multilingual:** feed the same requirement in two languages (e.g. Japanese + English) and
  confirm they're matched as Unchanged/duplicate (cross-language), and that a clarification
  question is generated in the client's language.
- **MCP:** from an MCP client, run `get_requirement`, `check_code_against_requirement` on a real
  file, `find_shared_components`, and `get_project_progress`; confirm sensible, cited results.

---

## Decisions (locked)

1. **Deployment target** — **multi-project / multi-tenant** (many isolated projects in one
   instance; per-project scoping in the data model).
2. **LLM** — default **`gpt-5-mini`**, behind a **provider-agnostic `LLMClient`** so provider
   (**OpenAI / Anthropic Claude**) and model are swappable per project via config.
   **Cloud is fine — no on-prem inference needed.**
3. **Approval granularity** — **batch approve** (whole-document approval with per-item override)
   is the primary workflow.
4. **Starting state** — support **from-scratch**, **bootstrap from an existing/large corpus**,
   or anywhere in between.
5. **Languages** — input is **Japanese + English (English-primary)**; default canonical working
   language **English**; **output language is user-selected** at view time. (Architecture stays
   multilingual-capable for more languages later.)

**Deferred (out of scope for now):**

- **Issue-tracker sync / JSON issue endpoint** — dropped for now; revisit when Jira/GitLab
  integration is scheduled.
- **Authentication / SSO** — skipped for now (no login layer in the MVP). Projects are still
  separated by project id in the data model; an auth layer (JWT or OIDC) can be added later
  without reshaping the domain.
