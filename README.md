# Virtual-PM

**An AI Requirements Manager** — an AI project manager that reads everything a client sends
(documents, mockups, meeting transcripts) and keeps a single, always-current, **traceable** record
of what the team has agreed to build. It distinguishes new requirements from changes, flags vague
or conflicting requirements before they reach a developer, auto-drafts clarification questions, and
exposes the live requirements to developers through an **MCP server**. A human is always the
approver — **the AI proposes, the human commits**.

> **Status:** design phase. The system is fully specified but no application code has been written
> yet. The design lives in [Plan.md](Plan.md); the analysis and documentation live in [docs/](docs/).

## What it does

1. **Ingests anything** — PDF, DOCX, HTML, TXT, MD, images/mockups, meeting transcripts (any
   language).
2. **Extracts atomic requirements** in EARS syntax + user-story/acceptance-criteria, each cited
   back to its exact source span and linked up to the goal/feature it serves.
3. **Detects change semantically** against the agreed baseline — New / Changed / Unchanged /
   Removed.
4. **Scores quality/readiness** and **detects conflicts**, and **never silently passes a vague
   requirement** — it auto-drafts clarification questions instead.
5. **Routes everything through a human verification gate** with batch approval; approvals write
   immutable versions.
6. **Models requirements as a graph**, flags **shared components** and their change blast radius,
   and renders interactive cluster visualizations.
7. **Exposes the corpus to developers via MCP** — verify code against requirements, find shared
   components, and read real progress from the editor.

## Tech stack (planned)

FastAPI + Pydantic v2 · PostgreSQL + pgvector · provider-agnostic `LLMClient` (default
`gpt-5-mini`, OpenAI/Anthropic Claude swappable) · Instructor for structured output · BGE-M3
multilingual embeddings · Docling + PaddleOCR ingestion · NetworkX + graspologic (Leiden)
clustering · Sigma.js graph viz · FastMCP · SAQ + Redis · Next.js + shadcn/ui · Docker Compose. See
[docs/tech-stack.md](docs/tech-stack.md) and [docs/decisions.md](docs/decisions.md).

## Documentation

Start at **[docs/README.md](docs/README.md)**. Quick links:

- [Product overview](docs/overview.md) — what it is and why
- [Architecture & data flow](docs/architecture.md) — how it fits together
- [Data model & domain](docs/data-model.md) — entities, ER diagram, state machine
- [Technology stack](docs/tech-stack.md) — choices, licenses, alternatives
- [MCP server reference](docs/mcp-server.md) — the developer API
- [Glossary & methodology](docs/glossary.md) — EARS, INVEST, semantic diff, MCP, RLS…
- [Roadmap & verification](docs/roadmap.md) — phased build plan + acceptance tests
- [Plan.md](Plan.md) — the original design document
