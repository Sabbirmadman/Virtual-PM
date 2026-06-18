# Build Roadmap & Verification

> **Status:** design complete, no code written yet. This document captures the phased build plan
> and the acceptance tests that will prove the system works end-to-end.

## Phased build roadmap

### Phase 1 — Core domain + DB + multi-tenancy
Project/tenant model with (optional) Row-Level Security; `Requirement` / `RequirementVersion` /
`ChangeProposal` entities; the requirement **state machine with the readiness + conflict gate**;
the event log; the REST API; and the provider-agnostic `LLMClient`. This replaces ad-hoc tracking
with **enforced invariants** — the gate lives in code, not convention.

### Phase 2 — Ingestion + extraction + bootstrap
One format first (**PDF**), then DOCX/MD/HTML, then images, then transcripts. Output **EARS +
user-story** requirements with **source citations**. Include **bootstrap mode** — ingest a large
existing corpus in one batch.

### Phase 3 — Intelligence passes
In order: semantic **change detection** → **quality/readiness** linter → **conflict detection** →
**shared-component detection & multi-dimensional clustering** → **intent/direction synthesis** →
**auto-drafted clarification questions**.

### Phase 4 — Frontend app (first-class deliverable)
Next.js + shadcn/ui web app: project switcher, source upload, **batch review queue**,
progress/intent dashboard, traceability matrix, interactive requirement **graph viz** (clusters &
shared components), and the **output-language selector**.

### Phase 5 — MCP server
Developer tools/resources; wire `check_code_against_requirement`, `get_project_progress`,
`find_shared_components`, `get_project_intent` / `check_alignment`. See [mcp-server.md](mcp-server.md).

### Phase 6 — Exports
ReqIF / markdown / HTML traceability exports; git commit/test linking.
*(Issue-tracker sync and authentication are deferred to a later phase.)*

## Suggested dependency order

```mermaid
graph LR
  P1[1. Core domain + DB + tenancy] --> P2[2. Ingestion + extraction + bootstrap]
  P2 --> P3[3. Intelligence passes]
  P1 --> P5[5. MCP server]
  P3 --> P4[4. Frontend app]
  P3 --> P5
  P4 --> P6[6. Exports]
  P3 --> P6
```

Phase 1 unblocks everything (it defines the source of truth and the gate). Ingestion/extraction
(2) feed the intelligence passes (3). The frontend (4) and MCP (5) both read the corpus produced by
1–3. Exports (6) come last.

## Verification — proving it works end-to-end

| Area | Test | Pass criteria |
|---|---|---|
| **Ingestion** | Feed a sample PDF, a DOCX, a mockup PNG, and a transcript | Each yields cited, structured requirements |
| **Change detection** | Feed v1 then v2 of the same spec | Correct New/Changed/Unchanged/Removed classification with before/after diffs |
| **Quality gate** | Feed a deliberately vague requirement | Flagged **Vague** with specific spans + a drafted clarification question; cannot enter `Ready` |
| **Conflict** | Introduce a contradicting requirement | The pair is surfaced with an explanation; the gate blocks it |
| **Human loop** | Approve / edit / reject in the queue | An approval writes a new immutable version; prior text is retained |
| **Shared components** | Feed two requirements referencing the same element (e.g. last purchase in profile + in purchase list) | One `Component` detected, both consumers linked, flagged shared with a correct change blast-radius |
| **Clustering & viz** | Render the corpus | A readable graph that re-slices by dimension (goal / feature / data-entity / screen / component) with sensible clusters |
| **Multilingual** | Feed the same requirement in Japanese + English | Matched as Unchanged/duplicate across languages; clarification question generated in the client's language |
| **MCP** | From an MCP client run `get_requirement`, `check_code_against_requirement` on a real file, `find_shared_components`, `get_project_progress` | Sensible, cited results |

---

*See [overview.md](overview.md) for the locked decisions and non-goals, and
[architecture.md](architecture.md) for how each phase's components fit together.*
