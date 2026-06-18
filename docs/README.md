# Virtual PM — Documentation

**Virtual PM** is an **AI Requirements Manager**: an AI project manager that reads everything a
client sends — documents, mockups, meeting transcripts — and keeps a single, always-current,
**traceable** record of what the team has agreed to build. It distinguishes new requirements from
changes, flags vague or conflicting requirements before they reach a developer, auto-drafts
clarification questions, and exposes the live requirements to developers through an **MCP server**.
A human is always the approver — **the AI proposes, the human commits**.

> **Project status:** design complete; no code written yet. This documentation set describes the
> system as specified in [Plan.md](../Plan.md). It is the authoritative analysis of that design.

## Documentation map

| Document | What it covers | Start here if you want to… |
|---|---|---|
| [overview.md](overview.md) | Product overview — problem, solution, the 11 capabilities, cross-cutting principles, locked decisions, non-goals | Understand *what the system is and why* |
| [architecture.md](architecture.md) | The six logical layers, the [A]–[I] end-to-end pipeline, concrete processing flows, cross-cutting concerns, deployment topology | Understand *how it fits together* |
| [data-model.md](data-model.md) | All 16 domain entities, the ER diagram, the graph-not-tree structure, multi-dimensional clustering, the Requirement state machine | Understand *the domain model and database* |
| [tech-stack.md](tech-stack.md) | Every technology choice with role, license, alternatives, and June-2026 verification notes | Understand *what to build it with* |
| [decisions.md](decisions.md) | Architecture decision record — the four stack corrections (Leiden→graspologic, arq→SAQ, D3 rationale, WhisperX license) with full rationale | See *what changed from the plan and why* |
| [mcp-server.md](mcp-server.md) | The MCP tools & resources for developers, transports, and example in-editor workflows | Integrate code/editor tooling with the requirements |
| [glossary.md](glossary.md) | EARS, INVEST, requirements smells, ReqIF, semantic change detection, Leiden, MCP, RLS, and more | Look up a term or methodology |
| [roadmap.md](roadmap.md) | The 6-phase build plan, dependency order, and the end-to-end verification/acceptance tests | Plan implementation or test coverage |

## The system at a glance

```mermaid
flowchart TD
  SRC[Client artifacts<br/>PDF / DOCX / HTML / MD / img / transcript<br/>any language] --> ING[1. Ingestion<br/>parse · OCR · vision · embed → pgvector]
  ING --> EXT[2. Extraction<br/>prose → atomic EARS requirements<br/>+ user story + acceptance criteria · cite source]
  EXT --> INT[3. Intelligence passes<br/>change · quality/readiness · conflict<br/>shared-component · intent/direction · clarify]
  INT --> HUM[4. Human verification<br/>approve / edit / reject · batch approval<br/>AI proposes — human commits]
  HUM --> CORE[5. Core domain<br/>FastAPI + Postgres/pgvector<br/>state machine + readiness gate · versioning · graph]
  CORE --> MCP[6a. MCP server<br/>developer tools in-editor]
  CORE --> UI[6b. Web UI<br/>review queue · dashboard · graph viz · exports]
```

## Key design pillars

- **Requirements are a graph, not a tree.** The same element can belong to many requirements; the
  system models this and **flags shared components** so a change's blast radius is visible.
- **Postgres is the single source of truth** (relational core + `pgvector`). It enforces the
  readiness/conflict gate, append-only versioning ("nothing is lost"), and the traceability graph.
- **Multilingual by design** (Japanese + English, English-primary; output language user-selected).
- **Multi-project / multi-tenant**, with per-project LLM-provider config.
- **Provider-agnostic LLM** — default `gpt-5-mini`, OpenAI / Anthropic Claude swappable per project.
- **Human-in-the-loop gate** — nothing auto-commits to the baseline.

## Source

The single design document this set is derived from is [Plan.md](../Plan.md).
