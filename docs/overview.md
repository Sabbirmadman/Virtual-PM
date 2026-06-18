# Product Overview — Virtual PM (AI Requirements Manager)

## The problem

A development team receives client input continuously and in many forms — PDFs, Word/HTML
documents, plain text, markdown, design mockups/images, and meeting transcripts. Today a human
project manager has to read all of it, decide what is a **new** requirement versus a **change** to
an existing one, notice when a feature is **under-specified** or **contradicts** something agreed
earlier, and chase the client for clarification. This is slow, error-prone, and the "why did this
requirement change" trail is easily lost.

## The solution

Virtual PM automates that PM role. It ingests any client artifact, extracts atomic requirements,
detects what is **new / changed / unchanged / removed** against the current agreed baseline,
flags **ambiguity and conflicts** for a human to verify, and auto-drafts **clarification
questions**. A human always stays in the loop as the approver — **the AI proposes, the human
commits**. A companion **MCP server** lets developers (in Claude Code or any MCP client) point at
code and ask "does this meet the client's requirements, what needs to change, and how far along is
the project?"

> **An AI project manager that reads everything a client sends — documents, mockups, meeting
> transcripts — and keeps a single, always-current, traceable record of what the team has agreed
> to build.** It automatically distinguishes new requirements from changes, detects vague or
> conflicting requirements before they reach a developer, and asks the client the right clarifying
> questions. Through an MCP server, developers verify their code against the live requirements and
> see real project progress without leaving their editor.

## What it does, precisely

1. **Understand intent & direction.** Beyond individual requirements, the system maintains a model
   of *what the client is ultimately trying to build* (product vision, goals, the features that
   serve them) and tracks *where development is heading over time*. It can answer "what does the
   client want?" and "is what we're building still aligned with that?", and flag **drift** when new
   requirements or actual code pull away from the stated intent.
2. **Ingest anything.** PDF, DOCX, HTML, TXT, MD, images/mockups, and meeting transcripts —
   normalized into structured text + extracted visual/table content, with the original kept as the
   cited source.
3. **Extract atomic requirements, anchored to goals.** Prose becomes discrete, testable
   requirement statements (EARS "the system shall…" plus a user-story / acceptance-criteria view),
   each linked back to the exact source span **and** up to the goal/feature it serves.
4. **Detect change semantically.** New extractions are compared against the baseline by **meaning,
   not text**, and classified **New / Changed (with before/after diff) / Unchanged / Removed**.
5. **Score quality / readiness.** Every requirement is linted for ambiguity and incompleteness
   (requirements-smells + INVEST) → a *ready to build / needs detail / vague* verdict.
6. **Detect conflicts.** Requirements that contradict each other (including a new one that
   conflicts with an already-agreed one, or with stated direction) are surfaced with an
   explanation.
7. **Always clarify the vague.** Any requirement scored vague/incomplete — or any conflict, or any
   intent↔detail gap — automatically produces client-ready **clarification questions**. A vague
   requirement is never silently passed downstream: it is clarified or it stays blocked.
8. **Human verification gate.** Anything that is a change, vague, or conflicting is routed to a
   human reviewer who **approves, edits, or rejects** before it joins the baseline. Nothing
   auto-commits.
9. **Cluster multi-dimensionally & flag shared components.** Requirements are a **graph**, not a
   tree: a large requirement nests inner ones, and the same element (e.g. *"user's last purchase"*)
   can belong to many requirements at once. The system detects **shared components** and links
   every consumer so the team builds them once and sees a change's full blast radius.
10. **Visualize the graph meaningfully.** The requirement graph (clusters, shared components,
    intent→goal→feature→requirement roll-up) renders as interactive visualizations, reusing the
    **graphify** approach (knowledge graph → community detection → HTML/JSON).
11. **Expose to developers via MCP.** Developers query live requirements and project direction from
    their editor, check code against a requirement, find shared components, and read real progress.

## Cross-cutting principles

- **Multilingual by design.** End-to-end, not English-only with translation bolted on. Input is
  **Japanese + English (English-primary)**; the canonical working language is English; **output
  language is user-selected** at view time. Embeddings are multilingual so semantic
  change/conflict/shared-component detection works *across* languages.
- **Multi-project / multi-tenant.** Many isolated projects in one instance (own requirements,
  sources, intent, LLM-provider config, members), scoped by `project_id` with optional Postgres
  Row-Level Security.
- **Start from any state.** A project can begin **from scratch**, **bootstrap from an existing/large
  corpus** (one batch extraction + batch approval), or **anywhere in between**.

## Explicit non-goals (v1)

- Not a general issue tracker / sprint board (it complements one; issue-tracker sync is deferred).
- Not a code generator. It *verifies* code against requirements; it does not write the feature.
- The AI never finalizes a requirement change unilaterally — human approval is mandatory.

## Locked decisions

1. **Deployment** — multi-project / multi-tenant, per-project scoping in the data model.
2. **LLM** — default `gpt-5-mini` behind a provider-agnostic `LLMClient` (OpenAI / Anthropic Claude
   swappable per project via config). Cloud is fine — no on-prem inference needed.
3. **Approval granularity** — batch approve (whole-document approval with per-item override) is the
   primary workflow.
4. **Starting state** — from-scratch, bootstrap from a corpus, or anywhere in between.
5. **Languages** — Japanese + English (English-primary); canonical working language English; output
   language user-selected.

## Deferred (out of scope for now)

- **Issue-tracker sync / JSON issue endpoint** — revisit with Jira/GitLab later.
- **Authentication / SSO** — no login layer in the MVP; projects are still separated by `project_id`
  in the data model, and an auth layer (JWT or OIDC) can be added later without reshaping the
  domain.

---

*See [architecture.md](architecture.md) for how the system fits together,
[data-model.md](data-model.md) for the domain entities, [tech-stack.md](tech-stack.md) for the
technology choices, [mcp-server.md](mcp-server.md) for the developer API, and
[glossary.md](glossary.md) for terminology.*
