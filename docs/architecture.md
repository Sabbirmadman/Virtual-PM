# Virtual PM — System Architecture & Data Flow

> Authoritative "how the system fits together" document for the AI Requirements
> Manager ("Virtual PM"). Derived from `Plan.md`; no component is introduced here
> that is not in the plan.

---

## 1. High-level overview

Development teams receive client input continuously and in many forms — PDFs,
Word/HTML docs, plain text, markdown, design mockups, and meeting transcripts.
A human project manager normally has to read all of it, decide what is a **new**
requirement versus a **change** to an existing one, notice when something is
**under-specified** or **contradicts** an earlier agreement, and chase the client
for clarification. That work is slow, error-prone, and the "why did this change"
trail is easily lost.

Virtual PM automates the PM role while keeping a human as the committing authority.
It ingests any client artifact, extracts **atomic requirements** (EARS + user-story
/ acceptance-criteria), detects what is **New / Changed / Unchanged / Removed**
against the current agreed baseline by **meaning, not text**, scores each
requirement for **ambiguity and readiness**, finds **conflicts**, detects **shared
components** (the same data/logic/UI element reused across requirements), maintains
a living model of **client intent and direction**, and auto-drafts **clarification
questions** for anything vague. Everything that is a change, vague, or conflicting
is routed through a **human verification queue** — the AI proposes, the human
commits. The agreed record lives in Postgres (relational core + `pgvector`), which
also **enforces the gate, the append-only versioning, and the traceability graph**.
A companion **MCP server** exposes the live requirements to developers inside their
editor so they can check code against requirements, find shared components, and read
real progress without leaving the IDE.

The shape of the solution is a **six-layer, mostly-sequential pipeline** whose
heavy stages run as **async (arq) jobs**, feeding a **transactional core domain**
that two consumers read from: a **Next.js web UI** and an **MCP server**.

---

## 2. The six logical layers

```mermaid
flowchart TD
    subgraph L1["1 · INGESTION (multimodal, arq worker)"]
        I1["format adapters → normalized text"]
        I2["multimodal parse: layout, tables, OCR, vision for mockups; transcript segmenter"]
        I3["chunk + embed → pgvector; keep source span"]
    end

    subgraph L2["2 · EXTRACTION (LLM)"]
        E1["prose → atomic requirements"]
        E2["emit EARS + user story + acceptance criteria"]
        E3["cite exact source span; tag Goal/Feature"]
    end

    subgraph L3["3 · INTELLIGENCE PASSES (arq; pgvector + LLM)"]
        P1["3a change detection — semantic diff vs baseline → New/Chg/Unchg/Rm"]
        P2["3b quality / readiness — smells + INVEST → ready/needs-detail/vague"]
        P3["3c conflict detection — embedding pair + NER overlap + LLM adjudication"]
        P4["3d shared-component detection & multi-dim clustering"]
        P5["3e intent / direction synthesis + drift alerts"]
        P6["3f clarify — auto-draft client-language questions"]
    end

    subgraph L4["4 · HUMAN VERIFICATION (review queue)"]
        H1["approve / edit / reject ChangeProposals"]
        H2["resolve Conflicts; approve ClarificationQuestions"]
        H3["AI proposes — human commits"]
    end

    subgraph L5["5 · CORE DOMAIN (FastAPI + Postgres/pgvector)"]
        C1["requirement state machine + readiness/conflict gate"]
        C2["append-only versioning · traceability graph · events"]
    end

    subgraph L6["6 · MCP SERVER + WEB UI"]
        M1["MCP server (FastMCP): tools+resources for developers"]
        M2["Web UI: review queue, progress dash, graph viz, exports"]
    end

    L1 --> L2 --> L3 --> L4 --> L5
    L5 --> M1
    L5 --> M2
```

### Layer 1 — Ingestion (multimodal)

- **Responsibility:** Turn any client artifact into normalized, citable, embedded
  text regardless of format or language.
- **Inputs:** Raw client artifacts — PDF, DOCX, HTML, TXT, MD, images/mockups,
  meeting transcripts (and audio) — arriving via upload / email / Box / Slack
  connector, in any language (mixed-language documents supported).
- **Outputs:** Normalized text + extracted tables + extracted visual content, each
  chunk carrying a **back-pointer to its source span** (so downstream requirements
  are citable), plus **dense+sparse embeddings written to `pgvector`**, and a
  per-segment **detected language**.
- **Key components:** IBM Docling (Granite-Docling) primary with Unstructured.io
  fallback for layout/table-preserving parse; PaddleOCR (PP-OCRv5) for scans;
  `gpt-5-mini` vision for mockups (UI elements, labels, intent); WhisperX (+Pyannote
  diarization) for audio transcripts; semantic (not fixed-token) chunking; BGE-M3
  embeddings into `pgvector`.
- **Connects to next:** Hands normalized text + source spans to Extraction; the
  embeddings it writes are the shared multilingual vector space the intelligence
  passes later query.

### Layer 2 — Extraction (LLM)

- **Responsibility:** Convert prose into discrete, testable requirement candidates,
  anchored both down to the source and up to client intent.
- **Inputs:** Normalized text + source spans from Ingestion.
- **Outputs:** `Extraction` records — atomic requirements emitted in **EARS** syntax
  (Ubiquitous / State-driven / Event-driven / Unwanted-behavior / Optional) plus a
  **user-story + Given/When/Then acceptance-criteria** view, each with an exact
  **source-span citation**, a **Goal/Feature tag** (new goals created when input
  introduces a new objective), and `text_by_lang` renderings.
- **Key components:** `gpt-5-mini` (default, behind the provider-agnostic
  `LLMClient`) with **Instructor** over OpenAI Structured Outputs (strict
  `json_schema`) for 100% schema-valid, validation-retried output. A higher-altitude
  pass also maintains `ProjectIntent` (see 3e).
- **Connects to next:** Feeds extracted requirement candidates into the intelligence
  passes, which compare them against the baseline embeddings produced in Ingestion.

### Layer 3 — Intelligence passes

- **Responsibility:** Analyze each new extraction along six dimensions to produce the
  proposals, findings, and questions a human will review.
- **Inputs:** New `Extraction`s + their embeddings + the current baseline (existing
  `Requirement`s and their embeddings in `pgvector`).
- **Outputs:** `ChangeProposal`s, `QualityFinding`s + readiness verdicts, `Conflict`s,
  `Component`s + `RequirementLink`s (with shared-flags) + cluster assignments,
  `ProjectIntent` / `DirectionEvent` / drift alerts, and `ClarificationQuestion`s.
- **Key components / the six passes:**
  - **3a Change detection (semantic diff):** embed each new extraction, cosine-match
    against baseline requirement embeddings — `>~0.95` Unchanged, `~0.7–0.95` Changed
    (LLM produces before/after rationale), no match New, baseline-with-no-match
    Removed → `ChangeProposal`s.
  - **3b Quality / readiness:** composite linter — requirements-smells (subjective /
    ambiguous / non-verifiable / negative / vague / optionality) + INVEST + an LLM
    reviewer for subjective dimensions → readiness verdict + specific spans + rewrite
    suggestions (the automated "definition of ready").
  - **3c Conflict detection:** two-phase — candidate pairs via embedding similarity +
    named-entity overlap, then LLM adjudication classifying the contradiction type;
    always run a new/changed requirement against the **agreed baseline**, not just
    within a batch.
  - **3d Shared-component detection & clustering:** NER + LLM extract the
    entities/UI/logic each requirement references; embedding co-reference resolution
    finds the **same component used in multiple places**, promotes it to a
    `Component`, links every consumer (`uses`/`shares`), and **flags it shared**
    (change blast radius). The `RequirementLink` graph is then clustered
    multi-dimensionally (Leiden community detection + `ClusterTag` facets).
  - **3e Intent / direction synthesis:** a higher-altitude LLM pass reads the goal
    set + recent change history, maintains the `ProjectIntent` "what the client is
    building" summary + "current direction" narrative, emits a `DirectionEvent` when
    the picture shifts, and raises **drift alerts** (changes quietly moving away from
    a stated goal, or code implementing something no goal covers) — the
    "project-direction radar."
  - **3f Clarify:** **any** requirement scored vague/incomplete, any conflict, or any
    intent↔detail gap auto-drafts precise, **client-language** clarification questions
    (optionally mirrored in the team language). A vague requirement is never silently
    passed downstream.
- **Connects to next:** Everything that is a change, vague, or conflicting is routed
  to Human Verification. Nothing here mutates the baseline.

### Layer 4 — Human verification

- **Responsibility:** Be the human-in-the-loop gate; nothing auto-commits.
- **Inputs:** `ChangeProposal`s, `Conflict`s, `QualityFinding`s, and drafted
  `ClarificationQuestion`s, each presented with its cited source and diff.
- **Outputs:** Verdicts — **approve / edit / reject** proposals, **resolve**
  conflicts, **send** questions. On approve, an immutable `RequirementVersion` is
  written.
- **Key components:** Next.js review queue. **Batch approval is the primary
  workflow** — a whole document's worth of proposals reviewed/approved together with
  per-item override, so onboarding a large existing spec is fast.
- **Connects to next:** Approvals are committed through the Core Domain, which writes
  the new version and re-evaluates the gate.

### Layer 5 — Core domain

- **Responsibility:** Be the transactional system of record and enforce the
  invariants.
- **Inputs:** Approved verdicts from Human Verification; trace links from MCP.
- **Outputs:** Persisted `Requirement` state transitions, immutable
  `RequirementVersion` history, `TraceLink` edges, and an event/audit log.
- **Key components:** FastAPI over PostgreSQL (+`pgvector`, RLS). Enforces the
  **readiness/conflict gate as a state-machine guard**, keeps the **append-only
  version history** ("nothing is lost"), and maintains the **traceability graph** as
  first-class edges.
- **Connects to next:** Serves as the single source of truth that both the MCP server
  and the Web UI read from; also feeds the graph build.

### Layer 6 — MCP server + Web UI

- **Responsibility:** Expose the live requirements to the two audiences — developers
  (in-editor) and the team (web).
- **Inputs:** Reads from the Core Domain (Postgres).
- **Outputs:**
  - **MCP server (FastMCP, Python):** developer **tools** — `search_requirements`,
    `get_requirement`, `check_code_against_requirement`, `list_open_questions`,
    `list_blocked_requirements`, `get_project_progress`, `link_commit_to_requirement`,
    `get_requirement_history`, `get_project_intent`, `get_goal_progress`,
    `check_alignment`, `find_shared_components` / `get_component_consumers`,
    `get_requirement_graph` — and read-only **resources** (corpus + traceability
    matrix). Transport: stdio for local dev, streamable-HTTP for shared/remote;
    server-side input validation, pagination on list tools, audit-logging of every
    call.
  - **Web UI (Next.js + React + shadcn/ui + Tailwind):** review queue, progress/intent
    dashboard, interactive graph viz (Sigma.js + graphology, reusing **graphify**),
    output-language selector, and exports (ReqIF / markdown / HTML traceability
    matrix).
- **Connects to next:** Terminal consumers. (Issue-tracker sync is deferred.)

---

## 3. End-to-end pipeline — [A] through [I]

```mermaid
flowchart TD
    SRC["Client artifacts (PDF/DOCX/HTML/MD/img/transcript, any language)<br/>upload / email / Box / Slack connector"]
    A["[A] INGESTION — arq worker<br/>Docling/Unstructured · PaddleOCR · gpt-5-mini vision · WhisperX · lang-detect<br/>→ normalized text + tables + source spans"]
    B["[B] EMBED — BGE-M3 (dense+sparse) → pgvector<br/>(multilingual vector space)"]
    C["[C] EXTRACT — gpt-5-mini + Instructor<br/>prose → atomic reqs (EARS + user story + AC); tag Goal/Feature; cite span; text_by_lang"]
    D["[D] INTELLIGENCE PASSES — arq; pgvector + gpt-5-mini<br/>D1 change · D2 quality · D3 conflict · D4 shared-component · D5 intent/direction · D6 clarify"]
    E["[E] HUMAN VERIFICATION — Next.js review queue<br/>approve / edit / reject · resolve conflicts · send questions<br/>→ on approve: immutable RequirementVersion"]
    F["[F] CORE DOMAIN — FastAPI + Postgres<br/>state machine + gate · versioning · traceability graph · events"]
    G["[G] GRAPH BUILD<br/>Postgres edges → NetworkX → Leiden clusters → cache → Sigma.js / graphify"]
    H["[H] MCP SERVER — FastMCP<br/>tools+resources for developers in-editor"]
    I["[I] EXPORTS — ReqIF / markdown / HTML matrix<br/>(issue-tracker sync deferred)"]

    SRC --> A --> B --> C --> D --> E --> F
    F --> G
    F --> H
    F --> I
```

Stages **[A]** and **[D]** run on **arq + Redis workers** (async, off the request
path). The other stages run inside the FastAPI process or the Next.js frontend.

| Stage | Job | Tool / model | Produces | Async? |
|---|---|---|---|---|
| **[A] Ingestion** | Parse any artifact into normalized, citable text | Docling/Unstructured parse; PaddleOCR (scans); `gpt-5-mini` vision (mockups); WhisperX (audio); per-segment language detect | Normalized text + tables + **source spans** | **arq worker** |
| **[B] Embed** | Build the shared multilingual vector space | BGE-M3 (dense+sparse) → `pgvector` | Embeddings keyed to chunks/source spans | (within ingestion worker) |
| **[C] Extract** | Prose → atomic requirements | `gpt-5-mini` + **Instructor** (strict structured output) | `Extraction`s: EARS + user story + AC, Goal/Feature tag, source-span citation, `text_by_lang` | runs after ingest |
| **[D] Intelligence passes** | Analyze extractions 6 ways | `pgvector` similarity + `gpt-5-mini` (+ NER) | **D1** change → `ChangeProposal`s; **D2** quality/readiness verdict + `QualityFinding`s; **D3** `Conflict`s; **D4** `Component`s + links (shared-flagged) + clusters; **D5** `ProjectIntent`/`DirectionEvent`/drift alerts; **D6** `ClarificationQuestion`s | **arq worker** |
| **[E] Human verification** | Approve/edit/reject; resolve conflicts; send questions | Next.js review queue (batch approval primary) | Verdicts; **on approve → immutable `RequirementVersion`** | interactive |
| **[F] Core domain** | Persist + enforce invariants | FastAPI + Postgres | State transitions through the gate, versioning, traceability graph, events | interactive / transactional |
| **[G] Graph build** | Compute clusters & shared-component views | Postgres edges → NetworkX → **Leiden** → cache → Sigma.js / graphify | Clustered, dimension-sliceable graph for the UI | can run async |
| **[H] MCP server** | Serve developers in-editor | FastMCP (stdio / streamable-HTTP) | Tool + resource responses (search, check-code, progress, shared-components, intent, alignment) | interactive |
| **[I] Exports** | Generate read-only artifacts | ReqIF / markdown / HTML matrix generators | Exported traceability artifacts (issue-tracker sync deferred) | on demand |

**Async-job boundaries (explicit).** The two compute-heavy, latency-tolerant stages
— **[A] Ingestion** (parse/OCR/vision/ASR/embed) and **[D] Intelligence passes**
(many concurrent LLM + vector calls) — are dispatched to **async workers backed by
Redis** (the queue is **SAQ**; the plan's original `arq` is maintenance-only — see
[decisions.md](decisions.md#2-async-job-queue)), chosen because the queue is
async-native and ideal for many concurrent LLM/IO calls (Celery has no native
asyncio worker). An upload returns immediately after enqueuing the
ingestion job; results surface in the review queue when [D] completes. Everything
from **[E] onward** (review, commit, query, export) runs synchronously in the
FastAPI/Next.js processes against Postgres.

---

## 4. Request / processing flows

### (a) A client uploads a new PDF spec — traced end to end

1. **Upload.** A client artifact (a PDF) arrives via the upload endpoint (or email /
   Box / Slack connector), scoped to a `project_id`. The original blob is stored as a
   `Source` (the cited source of truth) and an **[A] ingestion job is enqueued on
   arq**; the request returns immediately.
2. **[A] Ingest (arq worker).** Docling parses layout/tables; PaddleOCR handles any
   scanned pages; `gpt-5-mini` vision extracts UI elements/intent from embedded
   mockups; language is detected per segment. The result is normalized text + tables,
   each chunk retaining a **source-span back-pointer**.
3. **[B] Embed.** Chunks are embedded with BGE-M3 (dense+sparse) into `pgvector`,
   joining the shared multilingual vector space.
4. **[C] Extract.** `gpt-5-mini` + Instructor turn the prose into atomic
   `Extraction`s — EARS + user story + acceptance criteria — each tagged with the
   Goal/Feature it serves (creating goals as needed) and carrying its source-span
   citation and `text_by_lang` renderings.
5. **[D] Intelligence passes (arq).** Each extraction is run through D1–D6: cosine
   change-detection against the baseline buckets it New/Changed/Unchanged/Removed and
   emits `ChangeProposal`s; the readiness linter scores ready/needs-detail/vague with
   spans; conflict detection pairs it against the **agreed baseline** and adjudicates;
   shared-component detection promotes reused elements to `Component`s and flags them;
   intent synthesis updates `ProjectIntent` and may log a `DirectionEvent` or drift
   alert; and any vague/conflicting item auto-drafts **client-language clarification
   questions**.
6. **[E] Human verification.** The reviewer sees each proposal with its cited source,
   diff, quality findings, and conflicts, and approves / edits / rejects. Approvals
   write **immutable `RequirementVersion`s**.
7. **[F] Core domain.** Each approval is committed through the FastAPI/Postgres core,
   which moves the `Requirement` through its state machine subject to the
   **readiness/conflict gate** (a vague requirement or one with an open conflict /
   unanswered blocking question cannot enter `Ready`/`InProgress`), records the event,
   and updates the traceability graph.
8. **[G]/[H]/[I] Fan-out.** The updated baseline feeds the **graph build** (clusters +
   shared components re-computed and cached for the UI), is immediately queryable via
   the **MCP server**, and is available for **exports**.

### (b) Bootstrap ingestion of a large existing corpus + batch approval

1. **Bootstrap run.** A project that starts **from an existing/large corpus** triggers
   a **bootstrap ingestion** — the whole document set is fed through **[A]–[D]** to
   extract the full baseline at once (many ingestion + intelligence jobs fan out across
   arq workers; Batch/Flex LLM tiers keep this bulk pass cheap).
2. **One big proposal set.** Instead of a trickle, [D] produces a document's worth (or
   a corpus' worth) of `ChangeProposal`s, quality findings, conflicts, detected shared
   components, and drafted questions.
3. **[E] Batch approval (primary workflow).** The team reviews and **approves/rejects a
   whole document's proposals together**, with per-item override, rather than
   one-by-one — so a large existing spec is onboarded in one pass. Each approval still
   writes its own immutable `RequirementVersion`.
4. **Steady state.** After bootstrap, ongoing client input flows through the **normal
   change-detection pipeline** ([A]→[D]→[E]), reconciling each new artifact against the
   now-established baseline.

### (c) A developer queries via MCP from their editor

1. **Connect.** The developer's MCP client (Claude Code / any MCP client) connects to
   the **FastMCP server** — stdio locally, or streamable-HTTP at `/mcp` for the shared
   deployment.
2. **Query the live record.** The developer calls tools such as `get_requirement`,
   `search_requirements`, `check_code_against_requirement` (point at a file), 
   `find_shared_components` / `get_component_consumers` (what reuses an element + the
   change blast radius), `get_project_progress` / `get_goal_progress`,
   `get_project_intent`, and `check_alignment` (is this work drift from client
   intent?). List tools are paginated; every call is input-validated and audit-logged.
3. **Read from the source of truth.** Each tool reads the **same Postgres core** the
   review queue commits to — so the developer sees the live, human-approved baseline,
   with citations, not a stale copy.
4. **Write trace links back.** `link_commit_to_requirement` writes a `TraceLink` edge
   back into the Core Domain, closing the requirement↔code loop — which in turn feeds
   intent/alignment checks (code implementing something no goal covers can surface as
   drift).

---

## 5. Cross-cutting concerns

- **Multilingual by design.** Multilingual end-to-end, not English-only with
  translation bolted on. Ingestion/extraction, OCR, and the vision pass are
  language-aware (mixed-language docs supported); **BGE-M3** gives a cross-lingual
  vector space so change/conflict/shared-component detection matches a Japanese
  requirement against its English restatement; `Requirement`s store original-language
  text **and** per-language renderings (`text_by_lang`); **output language is
  user-selected** at view time; clarification questions are generated in the
  **client's language**. v1 input is Japanese + English (English-primary), canonical
  working language English, with the architecture left open to more languages.

- **Multi-tenancy / isolation.** The instance hosts **many projects at once**, each
  isolated — own requirements, sources, intent, LLM-provider config, and members —
  via per-tenant scoping on `project_id`, optionally hardened with **Postgres
  Row-Level Security**. **Auth is deferred** (no login layer in the MVP); projects are
  still separated by `project_id`, and a JWT/OIDC layer can be added later without
  reshaping the domain.

- **Readiness/conflict gate as a state-machine guard.** A `Requirement` moves
  `Draft → (quality gate) → Ready | NeedsDetail | Vague`, then `Ready → InProgress →
  Done`. A requirement with an **open `Conflict`** or an **unanswered blocking
  question** **cannot enter `Ready`/`InProgress`** — the "vague ≠ buildable" rule is
  enforced **in code by Postgres/the core domain, not by convention**. Every
  transition is an event (audit trail).

- **Append-only versioning ("nothing is lost").** Approval writes a new **immutable
  `RequirementVersion`** (text, author ai/human, reason, `supersedes_id`); the prior
  text is always retained. The baseline mutates only through approved versions —
  nothing else mutates it. Postgres is the source of truth; markdown / ReqIF / HTML
  exports are generated artifacts, not the truth.

- **Human-in-the-loop.** AI **proposes**, human **commits**. Anything that is a
  change, vague, or conflicting is routed to the review queue; **nothing
  auto-commits**, and the AI never finalizes a requirement change unilaterally.
  **Batch approval** is the primary path.

- **Async processing model.** Heavy stages — **[A] ingestion** and **[D] intelligence
  passes** — run as **SAQ + Redis** jobs (async-native, many concurrent LLM/IO calls;
  Redis pinned to `7.2-alpine` for license; SAQ replaces the plan's maintenance-only
  `arq`, see [decisions.md](decisions.md)). Uploads enqueue and return immediately;
  results appear in the queue when jobs finish.

- **Cost controls.** Centralized in the provider-agnostic `LLMClient`: **prompt
  caching** (static instructions/few-shots at the prompt head — up to ~90% input
  savings) on all calls; **Batch/Flex tiers** (~50% off) for non-urgent bulk passes
  (nightly lint/conflict/clustering and bootstrap); **standard tier only for
  interactive requirement changes**. The `LLMClient` also centralizes provider/model
  selection (per-project), retries, timeouts, and token accounting.

---

## 6. Deployment topology (Docker Compose)

```
nginx (TLS) ─┬─ /            → frontend (Next.js)
             ├─ /api         → FastAPI (REST)
             └─ /mcp         → FastAPI-mounted FastMCP (streamable-HTTP)

FastAPI ──> Postgres (+pgvector, RLS)      arq worker(s) ──> same Postgres + Redis
        ──> Redis (broker)                 embeddings service (BGE-M3, GPU/CPU)
        ──> OpenAI API (gpt-5-mini)        OCR/parse libs in worker image
Postgres: internal network only · healthchecks on pg/redis · secrets via .env
```

```mermaid
flowchart TD
    client["Browser / MCP client"] -->|TLS| nginx["nginx (TLS termination)"]
    nginx -->|/| fe["frontend (Next.js)"]
    nginx -->|/api| api["FastAPI (REST)"]
    nginx -->|/mcp| mcp["FastMCP (streamable-HTTP), mounted on FastAPI"]

    api --> pg[("Postgres + pgvector, RLS")]
    api --> redis[("Redis (broker)")]
    api -->|gpt-5-mini| openai["OpenAI API"]

    worker["arq worker(s)<br/>OCR/parse libs in image"] --> pg
    worker --> redis
    worker --> emb["embeddings service<br/>BGE-M3 (GPU/CPU)"]
    mcp --- api

    classDef internal fill:#eef,stroke:#557;
    class pg,redis,emb internal;
```

**Services and how they network.**

- **nginx (TLS).** Single TLS-terminating entry point. Routes `/` → frontend,
  `/api` → FastAPI REST, and `/mcp` → the FastMCP streamable-HTTP endpoint
  **mounted on the same FastAPI process** (one process serves REST + MCP).
- **frontend (Next.js).** Serves the review queue, dashboards, graph viz, and
  exports UI; talks to the API through nginx.
- **FastAPI (+ mounted FastMCP).** The core domain and the MCP HTTP transport. Calls
  **Postgres** (+pgvector, RLS), enqueues jobs on **Redis**, and calls the **OpenAI
  API** (`gpt-5-mini`, via the `LLMClient`).
- **arq worker(s).** Run the async **[A] ingestion** and **[D] intelligence** jobs.
  The worker image bundles the OCR/parse libraries; workers read/write the **same
  Postgres** and pull jobs from **Redis**, and call the **embeddings service**.
- **embeddings service.** Self-hosted **BGE-M3** (GPU or CPU) producing the
  dense+sparse multilingual vectors written to `pgvector`.
- **Postgres (+pgvector, RLS).** The system of record and the vector store in one DB
  — **internal network only, not exposed externally**.
- **Redis.** Broker for arq (pinned `redis:7.2-alpine`).

**Operational notes.** Postgres is reachable only on the internal Compose network;
**healthchecks** run on Postgres and Redis; **secrets are supplied via `.env`**.
Single-host self-host for now; the design notes Kubernetes as a later option.
