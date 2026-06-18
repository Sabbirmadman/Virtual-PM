# MCP Server — Developer Integration Reference

Virtual PM exposes its live requirements corpus to developer tooling through an **MCP (Model
Context Protocol) server** built on **FastMCP**. The goal: a developer working in Claude Code (or
any MCP client) can verify code against the client's live requirements, find which components are
shared, and read real project progress **without leaving the editor**.

## Transport & hosting

- **One process serves both REST and MCP.** The FastMCP app is mounted on the same FastAPI
  service, so REST lives at `/api` and MCP at `/mcp`.
- **stdio** transport for local development.
- **Streamable-HTTP** transport for shared/remote use. Register with:
  ```
  claude mcp add --transport http virtual-pm https://<host>/mcp
  ```
- **Server-side guarantees:** input validation on every tool, pagination on all list tools, and
  audit-logging of every call. All access is scoped to a `project_id` (multi-tenant isolation).

## Tools

The server exposes tools across four concern areas — **read/search**, **code verification &
traceability**, **progress & intent**, and **graph / shared components**.

### Read & search

| Tool | Purpose | Typical inputs | Returns |
|---|---|---|---|
| `search_requirements` | Semantic + keyword search over the live requirements corpus | query, filters (status/feature/lang), pagination | Matching requirements with citations |
| `get_requirement` | Fetch one requirement's full record | requirement id (REQ-key) | Current text (EARS), user story, AC, status, readiness, links, source citation |
| `get_requirement_history` | Read the immutable version trail of a requirement | requirement id | Ordered `RequirementVersion` list (text, author ai/human, reason, timestamps) |
| `list_open_questions` | Outstanding clarification questions | filters (status, affects) | `ClarificationQuestion`s awaiting answers |
| `list_blocked_requirements` | Requirements that cannot enter Ready/InProgress | — | Requirements blocked by open conflict or unanswered blocking question, with the blocker |

### Code verification & traceability

| Tool | Purpose | Typical inputs | Returns |
|---|---|---|---|
| `check_code_against_requirement` | Assess whether a code file/function satisfies a requirement | requirement id, code (file path / snippet) | Verdict + gaps + what needs to change |
| `link_commit_to_requirement` | Create a `TraceLink` from a commit/test/issue to a requirement | requirement id, target ref (commit/test) | The created trace link |

### Progress & intent

| Tool | Purpose | Returns |
|---|---|---|
| `get_project_progress` | Real, computed progress for the project | Per-goal/feature/requirement completion roll-up |
| `get_project_intent` | What the client wants + current direction | `ProjectIntent` vision summary + current-direction narrative + confidence |
| `get_goal_progress` | Per-goal / per-feature completion | How far each goal is from done |
| `check_alignment` | Does a piece of work align with client intent, or is it drift? | Alignment verdict, with the goal(s) it serves or the drift it represents |

### Graph & shared components

| Tool | Purpose | Returns |
|---|---|---|
| `find_shared_components` | Elements (data/UI/logic/api) reused across requirements | Components flagged shared, with kind and consumers |
| `get_component_consumers` | Everything that reuses a given component | Consumer requirements — the **change blast radius** |
| `get_requirement_graph` | A cluster/dimension slice for the editor | A subgraph for one dimension (goal/feature/data-entity/screen/component/source) |

## Resources

- Read-only views of the **requirements corpus**.
- The **traceability matrix** (requirement ↔ code/commit/test/issue).

## Example developer workflows

**"Does my code satisfy the requirement I'm implementing?"**
1. `search_requirements` or `get_requirement` to pull the target requirement.
2. `check_code_against_requirement` with the requirement id and the file you're editing →
   verdict + gaps.
3. `link_commit_to_requirement` once the work lands, creating a trace link for progress tracking.

**"Am I about to break something else?"**
1. `find_shared_components` (or `get_component_consumers` for a known component) → every other
   requirement that depends on the element you're changing — its blast radius.

**"Where does the project actually stand, and is my work aligned?"**
1. `get_project_intent` → what the client is ultimately building + current direction.
2. `get_project_progress` / `get_goal_progress` → real completion per goal/feature.
3. `check_alignment` on your current work → confirms it serves a goal, or flags it as drift.

---

*The MCP layer reads from the same Postgres source of truth as the REST API and web UI — see
[architecture.md](architecture.md) ([H] MCP server) and [data-model.md](data-model.md) for the
underlying entities (`TraceLink`, `Component`, `ProjectIntent`, `RequirementVersion`).*
