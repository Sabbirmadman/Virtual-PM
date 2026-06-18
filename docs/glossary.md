# Virtual PM — Methodology & Glossary Reference

This document explains the domain concepts, requirements-engineering methodologies, and
algorithms that the **Virtual PM** (AI Requirements Manager) relies on. It is written so an
engineer or a project manager can understand the terminology used throughout
[`Plan.md`](../Plan.md) without prior background.

Entries are grouped by theme. Each entry gives a **definition**, the source it was checked
against, and an **In Virtual PM:** note explaining how this system uses the concept (with a
concrete, project-tied example where useful).

---

## 1. Requirements-engineering methods

### EARS (Easy Approach to Requirements Syntax)

**Definition.** EARS is a lightweight set of sentence templates that gently constrain how a
natural-language requirement is written, so the result is unambiguous and consistent while still
reading like plain English. It was developed by Alistair Mavin and colleagues at Rolls-Royce and
is widely used in safety-critical industries (aerospace, automotive, medical devices). EARS
recognises a small number of patterns, each keyed by a signal word; an author picks the pattern
that matches the requirement's nature and fills in the blanks. ([Alistair Mavin — official EARS
guide](https://alistairmavin.com/ears/), [EARS tutorial,
Terzakis](https://www.iaria.org/conferences2013/filesICCGI13/ICCGI_2013_Tutorial_Terzakis.pdf))

The patterns and their templates:

| Pattern | Keyword | Template | Example |
|---|---|---|---|
| **Ubiquitous** | *(none)* | `The <system> shall <response>.` | The system shall encrypt all stored documents at rest. |
| **State-driven** | `While` | `While <precondition(s)>, the <system> shall <response>.` | While a project is in bootstrap mode, the system shall queue all extractions for batch approval. |
| **Event-driven** | `When` | `When <trigger>, the <system> shall <response>.` | When a new source is uploaded, the system shall extract atomic requirements from it. |
| **Unwanted behaviour** | `If / Then` | `If <trigger>, then the <system> shall <response>.` | If an extracted requirement is scored vague, then the system shall draft a clarification question. |
| **Optional feature** | `Where` | `Where <feature is included>, the <system> shall <response>.` | Where issue-tracker sync is enabled, the system shall mirror approved requirements to the tracker. |
| **Complex** | `While` + `When`/`If` | `While <precondition>, when <trigger>, the <system> shall <response>.` | While a requirement has an open conflict, when a reviewer approves it, the system shall block the transition to Ready. |

**In Virtual PM:** The extraction stage (`[C] EXTRACT`) converts client prose into atomic
requirements emitted in EARS syntax, so every `Requirement.current_text` follows one of these
patterns. EARS is the canonical, machine-and-human-readable form stored in the baseline; it makes
requirements testable and makes the downstream quality linter and conflict detector far more
reliable than free-form prose.

### User story + acceptance criteria (Given / When / Then, Gherkin)

**Definition.** A **user story** frames a requirement from the user's perspective in the form
*"As a `<role>`, I want `<capability>`, so that `<benefit>`."* **Acceptance criteria** are the
concrete, testable conditions that must hold for the story to be "done." The
**Given / When / Then** structure (popularised by Behaviour-Driven Development and written in the
**Gherkin** syntax) expresses each criterion as: *Given* a starting context, *When* an action
occurs, *Then* an observable outcome is expected. This is the executable-specification companion
to a user story.

**In Virtual PM:** Alongside the EARS text, the extraction pass emits a `user_story` and
`acceptance_criteria` (Given/When/Then) view for each requirement
(`Extraction.user_story`, `Extraction.acceptance_criteria`). EARS gives a precise "system shall"
statement; the user-story/Given-When-Then view gives a human-friendly, test-shaped restatement.
Example for a requirement: *Given a client uploads a v2 spec, When extraction runs, Then each
changed requirement shows a before/after diff in the review queue.*

### INVEST criteria

**Definition.** INVEST is a checklist for assessing whether a user story is well-formed, first
articulated by Bill Wake in 2003. A good story is **I**ndependent (self-contained, not reliant on
other stories), **N**egotiable (a placeholder for a conversation, not a rigid contract),
**V**aluable (delivers real value to a user or customer), **E**stimable (detailed enough that the
team can size it), **S**mall (completable within a short window), and **T**estable (has clear
acceptance criteria you can verify). If a story fails a criterion, it should be reworded, split,
or rewritten. ([Agile Alliance — INVEST](https://agilealliance.org/glossary/invest/),
[Wikipedia — INVEST](https://en.wikipedia.org/wiki/INVEST_(mnemonic)))

**In Virtual PM:** The quality/readiness pass (`[D2]`, `3b. QUALITY / READINESS`) runs INVEST
checks as one half of its composite linter. A requirement that is, say, not **Testable** (no
verifiable acceptance criteria) or not **Small** (bundles several capabilities) is downgraded from
*Ready* toward *NeedsDetail*. INVEST plus requirements-smells together form the system's
automated, generalised "definition of ready."

### Requirements smells

**Definition.** A **requirements smell** is a textual pattern that signals a likely quality
problem in a natural-language requirement — analogous to a code smell. Smells cause
misinterpretation downstream, leading to design flaws and costly rework. Common categories that an
automated requirements linter checks for include:

- **Subjective language** — words whose meaning is not objectively defined (e.g. "user-friendly," "fast," "intuitive").
- **Ambiguous adverbs/adjectives** — vague qualifiers (e.g. "almost," "approximately," "as appropriate").
- **Non-verifiable terms** — terms that cannot be tested because they imply an imprecise extent (e.g. "sufficient," "adequate," "minimal").
- **Negative statements** — specifying what the system must *not* do, which is hard to verify exhaustively.
- **Vague terms** — words lacking a concrete referent (e.g. "etc.," "and/or," "to be determined").
- **Optionality / loopholes** — phrasing that lets a requirement be satisfied only "to a certain extent" (e.g. "if possible," "as far as practical," "where appropriate"), creating an escape hatch.

([Femmer et al., *Rapid quality assurance with Requirements
Smells*](https://arxiv.org/pdf/1611.08847), [Devopedia — Bad
Requirements](https://devopedia.org/bad-requirements))

**In Virtual PM:** The readiness linter (`3b`) is rule-based for these objective smells (dictionary
/ pattern matching, NALABS-style) and adds an LLM reviewer for the subjective dimensions. A hit
produces a `QualityFinding` (rule, severity, exact text span, rewrite suggestion). Crucially, the
plan enforces *"vague ≠ buildable"*: any requirement that smells vague/incomplete cannot enter
`Ready`/`InProgress` and automatically triggers a clarification question — it is never silently
passed to a developer.

### Definition of Ready (DoR)

**Definition.** In agile practice, the **Definition of Ready** is a team-agreed checklist a
backlog item must satisfy *before* it is pulled into development — e.g. it has acceptance
criteria, is estimated, has no blocking dependencies, and is understood by the team. It is the
"entry gate" complement to the Definition of Done.

**In Virtual PM:** The system **automates and generalises** the DoR rather than leaving it to
convention. The composite readiness gate (requirements-smells + INVEST + LLM review) computes a
machine verdict — `Ready` / `NeedsDetail` / `Vague` — and the Requirement state machine *enforces
in code* that an item with an open `Conflict` or an unanswered blocking `ClarificationQuestion`
cannot transition to `Ready` or `InProgress`. This turns a soft checklist into a hard, auditable
invariant in Postgres.

### ReqIF (Requirements Interchange Format)

**Definition.** ReqIF is an open, non-proprietary, XML-based standard for exchanging requirements
between different requirements-management (RM) tools. It was adopted as a formal specification by
the **Object Management Group (OMG)** in 2011 (current versions 1.1/1.2). A ReqIF file is defined
by an XML schema and carries both the data model (datatypes, attributes) and the requirement data
itself, so requirements can move between tools without information loss. Nearly all RM and SysML
tools support ReqIF import/export. ([OMG — ReqIF](https://www.omg.org/reqif/),
[Wikipedia — ReqIF](https://en.wikipedia.org/wiki/Requirements_Interchange_Format))

**In Virtual PM:** ReqIF is one of the read-only **export** formats (`[I] EXPORTS`, alongside
markdown and an HTML traceability matrix). Postgres remains the single source of truth; ReqIF is a
generated artifact that lets a client or partner ingest the agreed baseline into their own RM tool
(DOORS, Polarion, etc.) for interoperability, without coupling Virtual PM to those tools.

---

## 2. Algorithms & technical concepts

### Semantic change detection (embedding cosine similarity + bucket thresholds)

**Definition.** Instead of comparing requirements as text (which misses paraphrases and
cross-language restatements), the system compares them by **meaning**: each requirement is turned
into an embedding vector, and two requirements' similarity is measured with **cosine similarity**
(the cosine of the angle between their vectors, ranging roughly 0 = unrelated to 1 = identical
meaning). New extractions are matched against the existing baseline and bucketed by threshold.

**In Virtual PM:** Change detection (`3a` / `[D1]`) embeds each new extraction and cosine-matches it
against baseline requirement embeddings, using these buckets from the plan:

- **`> ~0.95` → Unchanged** — the requirement already exists, essentially identical in meaning.
- **`~0.7–0.95` → Changed** — same underlying requirement but materially different; an LLM then produces a before/after diff and rationale, creating a `ChangeProposal`.
- **No match → New** — no baseline requirement is close enough; treat as a new requirement.
- **Baseline requirement with no match in the new input → Removed** — it appears to have been dropped.

Because the embeddings are multilingual (see BGE-M3), a Japanese requirement and its English
restatement land close together and are correctly classified *Unchanged/duplicate* across
languages — exactly the multilingual verification case the plan calls for.

### pgvector and the HNSW index

**Definition.** **pgvector** is an open-source PostgreSQL extension that adds a `vector` column
type and similarity operators, letting you store embeddings and run nearest-neighbour search
directly in Postgres. **HNSW (Hierarchical Navigable Small World)** is a graph-based
**approximate nearest neighbour (ANN)** index: it builds a multi-layer proximity graph — sparse,
long-range links at the top for fast navigation, dense links at the bottom for precision — so a
query traverses from coarse to fine and finds near neighbours in far fewer comparisons than a
brute-force scan. HNSW gives a better speed-vs-recall tradeoff than the alternative IVFFlat index,
at the cost of slower builds and more memory. ([pgvector](https://github.com/pgvector/pgvector),
[Crunchy Data — HNSW with pgvector](https://www.crunchydata.com/blog/hnsw-indexes-with-postgres-and-pgvector))

**In Virtual PM:** Embeddings live in `pgvector` in the *same* Postgres as the relational domain,
so vector search is ACID-consistent with requirements data and there is only one datastore to run
(good to roughly 100M vectors per the plan). The HNSW index makes the cosine matching used by
change detection, conflict candidate-pairing, and shared-component co-reference fast at scale.

### Dense, sparse, and multilingual / cross-lingual embeddings

**Definition.** A **dense embedding** is a fixed-length vector of floats where meaning is
distributed across all dimensions — good for semantic similarity (paraphrases, synonyms). A
**sparse embedding** assigns weights to specific vocabulary terms (most dimensions zero) — good for
exact lexical / keyword matching. **Multilingual** embeddings place text from many languages into
one shared vector space; **cross-lingual** retrieval means a query in one language can match a
document in another because their vectors are close. **BGE-M3** (from BAAI, built on
XLM-RoBERTa) is notable for producing dense, sparse, and multi-vector (ColBERT-style)
representations simultaneously, supporting 100+ languages and inputs up to 8,192 tokens, with
state-of-the-art cross-lingual results. ([BAAI/bge-m3 on Hugging
Face](https://huggingface.co/BAAI/bge-m3), [BGE-M3
paper](https://arxiv.org/html/2402.03216v3))

**In Virtual PM:** BGE-M3 is the chosen embeddings model (`[B] EMBED`), self-hosted, dense+sparse.
Its cross-lingual strength is what makes the "multilingual by design" principle real: a
requirement written in Japanese and its English version match in the shared space, so semantic
change, conflict, and shared-component detection all work *across* languages rather than relying on
a translation step. Dense vectors drive semantic matching; sparse weights help when an exact
identifier or term must match.

### Community detection: Leiden vs Louvain

**Definition.** **Community detection** partitions a graph into clusters ("communities") whose
nodes are more densely connected to each other than to the rest of the graph, typically by
optimising **modularity**. The **Louvain** algorithm is fast and popular but has a known flaw: it
can produce **badly connected — even internally disconnected — communities** (studies found up to
~25% badly connected and ~16% disconnected when run iteratively). The **Leiden** algorithm
(Traag, Waltman, van Eck, 2019) adds an explicit *refinement phase* that **guarantees all
communities are connected**, converges to locally optimal assignments under iteration, and is
typically *faster* than Louvain while finding higher-quality partitions. ([Traag et al., *From
Louvain to Leiden*, Scientific Reports](https://www.nature.com/articles/s41598-019-41695-z),
[Leiden algorithm — Wikipedia](https://en.wikipedia.org/wiki/Leiden_algorithm))

**In Virtual PM:** The graph-build stage (`[G] GRAPH BUILD`) loads `RequirementLink` edges from
Postgres into NetworkX and runs **Leiden** to find communities, which become the clusters the UI
renders (via Sigma.js / the graphify export). Leiden is preferred precisely because a requirements
graph cluster that is internally disconnected would be meaningless to a PM — Leiden's connectivity
guarantee yields clusters (by goal, feature, data entity, screen, component) that hold together as
coherent groups.

### Knowledge graph, shared-component detection, and NER co-reference resolution

**Definition.** A **knowledge graph** represents entities as nodes and their relationships as typed
edges, so structure can be queried and traversed. **Named Entity Recognition (NER)** extracts the
salient entities (data objects, UI elements, logic units) mentioned in text. **Co-reference
resolution** decides when different mentions — possibly in different requirements or different
languages — refer to the *same* underlying entity, typically by combining string/NER signals with
embedding similarity. **Shared-component detection** is the application of this: finding one
element referenced from multiple requirements.

**In Virtual PM:** Requirements are modelled as a **graph, not a tree** (`RequirementLink` is
many-to-many). Stage `3d` runs NER + LLM to extract the entities each requirement references, then
resolves co-references across requirements via embedding similarity to detect when *the same*
element is used in several places. The canonical example from the plan: *"the user's last
purchase"* appears in both the user-profile requirement and the purchase-list requirement; the
system promotes it to one `Component`, links every consumer (`uses` / `shares`), and **flags it as
shared** so the team builds it once and can see the full **blast radius** of any change to it. The
clustered graph is then visualised (reusing the **graphify** knowledge-graph → community-detection →
HTML/JSON approach).

### MCP (Model Context Protocol)

**Definition.** **MCP** is an open protocol that standardises how applications expose context and
capabilities to LLM clients. Two of its primitives matter here:

- **Tools** are *model-controlled* actions the LLM can invoke (functions with typed inputs/outputs) — e.g. "search requirements," "check this code against a requirement."
- **Resources** are *application-controlled*, read-only data sources identified by URI (files, schemas, views) that the client supplies as context, rather than the model calling them as actions.

MCP servers communicate over a **transport**. **stdio** spawns the server as a local child process
and talks over standard input/output — simplest, lowest-latency, single-client, ideal for local
dev. **Streamable HTTP** (the current recommended network transport, introduced March 2025)
exposes a single HTTP endpoint accepting POST/GET, optionally upgrading to an SSE stream for
streaming/notifications — suitable for remote, multi-client, shared deployments. ([MCP spec —
Transports](https://modelcontextprotocol.io/specification/2025-03-26/basic/transports), [stdio vs
Streamable HTTP](https://kirkryan.co.uk/stdio-vs-streamable-http-choosing-the-right-mcp-transport/))

**In Virtual PM:** The MCP server (`[H]`, FastMCP, mounted on FastAPI) lets developers query the
live requirements from their editor. It exposes **tools** such as `search_requirements`,
`get_requirement`, `check_code_against_requirement`, `find_shared_components`,
`get_project_progress`, `get_project_intent`, and `check_alignment`, plus read-only **resources**
(the requirements corpus and traceability matrix). It uses **stdio** for local development and
**streamable-HTTP** (mounted at `/mcp`) for shared/remote use, with server-side input validation,
pagination, and per-call audit logging.

### Postgres Row-Level Security (RLS) for multi-tenancy

**Definition.** **Row-Level Security** is a PostgreSQL feature (9.5+) that attaches *policies* to a
table so every `SELECT`/`INSERT`/`UPDATE`/`DELETE` is automatically filtered by a predicate — for
example, "this row is visible only if its `tenant_id` matches the current tenant." The application
sets a tenant context at runtime (a session variable), and the database enforces isolation **even
if** the application code forgets a `WHERE tenant_id = …` clause. This centralises isolation in the
database and removes it from every developer's hands. (Note: tables under RLS should index
`tenant_id` as a leading column for performance.) ([AWS — Multi-tenant isolation with PostgreSQL
RLS](https://aws.amazon.com/blogs/database/multi-tenant-data-isolation-with-postgresql-row-level-security/),
[Crunchy Data — RLS for tenants](https://www.crunchydata.com/blog/row-level-security-for-tenants-in-postgres))

**In Virtual PM:** The tool is multi-project / multi-tenant — many isolated projects in one
instance, each with its own requirements, sources, intent, LLM-provider config, and members.
Isolation is enforced via per-project scoping (`project_id`) backed by Postgres **RLS**, so one
project can never read another's data even through an application bug. (Authentication/SSO is
deferred per the plan, but the `project_id` scoping that RLS keys on is in the data model from day
one.)

### Human-in-the-loop ("AI proposes, human commits")

**Definition.** A **human-in-the-loop (HITL)** design keeps a person as the decision authority over
an AI system's outputs: the model generates proposals, but a human approves, edits, or rejects them
before they take effect. This catches model errors, preserves accountability, and builds trust for
consequential changes.

**In Virtual PM:** This is the system's central principle — *the AI proposes, the human commits.*
Anything that is a change, vague, or conflicting is routed to a **review queue** (`[E] HUMAN
VERIFICATION`) where a reviewer approves / edits / rejects `ChangeProposal`s, resolves `Conflict`s,
and approves auto-drafted `ClarificationQuestion`s. **Nothing auto-commits**: approval writes a new
immutable `RequirementVersion` (append-only — "nothing is lost"), and the AI never finalises a
baseline change unilaterally. **Batch approval** (a whole document's proposals at once, with
per-item override) is the primary workflow so onboarding a large existing spec stays fast.

---

## Quick reference: how the methods map to the pipeline

| Pipeline stage (Plan.md) | Methods / concepts applied |
|---|---|
| `[B] EMBED` | dense+sparse multilingual embeddings (BGE-M3), pgvector + HNSW |
| `[C] EXTRACT` | EARS patterns, user story + Given/When/Then |
| `[D1]` change detection | cosine similarity + bucket thresholds (Unchanged/Changed/New/Removed) |
| `[D2]` quality / readiness | requirements smells + INVEST → automated Definition of Ready |
| `[D3]` conflict detection | embedding pairs + NER overlap + LLM adjudication |
| `[D4]` shared components | knowledge graph, NER co-reference resolution, shared-component flagging |
| `[E]` human verification | human-in-the-loop, immutable versioning |
| `[G]` graph build | community detection (Leiden over Louvain) |
| `[H]` MCP server | MCP tools vs resources, stdio / streamable-HTTP |
| core domain | Postgres RLS multi-tenancy |
| `[I]` exports | ReqIF, markdown, HTML traceability matrix |
