# Data Model & Domain — Virtual PM (AI Requirements Manager)

## 1. The central idea

Virtual PM keeps a single, always-current, traceable record of what a development team has
agreed to build. Three ideas shape every entity below.

**Requirements form a GRAPH, not a tree.** It is tempting to model requirements as a
hierarchy: a goal contains features, a feature contains requirements, a requirement contains
sub-requirements. That hierarchy exists here — the `ProjectIntent → Goal → Feature → Requirement
→ TraceLink` roll-up, plus requirement nesting via `parent_req_id` — but it is only *one
dimension* of the real structure. The same underlying element can belong to many requirements at
once (the canonical example: *"user's last purchase"* appears both in the user-profile
requirement and in the purchase-list requirement). A single requirement can attach to several
features, reuse many shared `Component`s, and depend on or duplicate other requirements. These
many-to-many edges (`RequirementLink`) make the structure a graph; the tree is just the view you
get by following one relation. This is what lets the system answer high-altitude questions ("what
is the client building?"), low-altitude ones ("does this function meet REQ-x?"), and
cross-cutting ones ("everything that touches the *last-purchase* component") from the same data.

**Postgres is the single source of truth.** The relational core *and* the vector embeddings
(via `pgvector`) live in one PostgreSQL database. Postgres — not application convention — enforces
the readiness/conflict gate, the append-only version history, and the traceability graph as
first-class edges. Optional read-only exports (markdown, ReqIF, HTML traceability matrix) are
generated artifacts, never the truth.

**Nothing is ever lost (append-only versions).** A requirement's text is never overwritten in
place. Every approved change writes a new immutable `RequirementVersion` that records who authored
it (AI or human), why, and which version it supersedes. The "why did this requirement change"
trail — the thing humans lose today — is structurally guaranteed. The AI proposes
(`ChangeProposal`); a human commits; the commit materializes as a new version.

---

## 2. Entity reference

Every entity is defined with its purpose, its key fields (reproduced from the plan with each
field's meaning), and its relationships and cardinalities to other entities.

### ProjectIntent

**Purpose.** The living model of *what the client ultimately wants to build* — the product vision
and the current direction of development, maintained by a higher-altitude LLM pass over the goal
set and recent change history.

**Key fields.**
- `id` — primary key.
- `vision_summary` — a concise "what the client is building" narrative.
- `current_direction` — a narrative describing where development is currently heading.
- `confidence` — how confident the synthesis is in this intent model.
- `updated_at` — when the intent model was last regenerated.

**Relationships.**
- ProjectIntent **1:N** Goal — an intent is served by many goals (`Goal.intent_id`).
- ProjectIntent **1:N** DirectionEvent — many direction shifts are logged against one intent
  (`DirectionEvent.intent_id`).

### Goal

**Purpose.** A client objective or outcome the product serves. Goals sit directly under the
intent and group features. New goals are created when client input introduces a new objective.

**Key fields.**
- `id` — primary key.
- `intent_id` — FK to the ProjectIntent this goal serves.
- `title` — short name of the objective.
- `description` — fuller description of the outcome.
- `priority` — relative importance.
- `status` — lifecycle/progress state of the goal.
- `source_evidence[]` — references to the source material that evidences this goal.

**Relationships.**
- Goal **N:1** ProjectIntent (`intent_id`).
- Goal **1:N** Feature — a goal groups many features (`Feature.goal_id`).
- Goal participates as a target in the requirement graph via `RequirementLink` (a requirement can
  attach to a feature/goal context) and as a clustering dimension via `ClusterTag` (`dimension =
  goal`).

### Feature

**Purpose.** A capability under a Goal that groups requirements. The mid-level unit between an
objective and the atomic requirements that realize it.

**Key fields.**
- `id` — primary key.
- `goal_id` — FK to the parent Goal.
- `title` — capability name.
- `description` — what the capability does.
- `status` — lifecycle state.
- `% complete` — completion percentage (per-feature progress).

**Relationships.**
- Feature **N:1** Goal (`goal_id`).
- Feature **1:N** Component (optional ownership) — a component may name an owning feature
  (`Component.owner_feature_id`).
- Feature **M:N** Requirement — requirements attach to features through `RequirementLink`
  (`target_type = feature`, `relation = implements`); a requirement can attach to many features
  and a feature groups many requirements.
- Feature is a clustering dimension via `ClusterTag` (`dimension = feature`).

### DirectionEvent

**Purpose.** A logged point in time where the project's direction meaningfully shifted — giving a
readable timeline of where the project has been heading and why. Emitted by the intent/direction
synthesis pass (and can accompany a drift alert).

**Key fields.**
- `id` — primary key.
- `intent_id` — FK to the ProjectIntent whose direction shifted.
- `summary` — human-readable description of the shift.
- `trigger_source_id` — FK to the Source whose ingestion triggered the shift.
- `prev_direction` — the direction narrative before the shift.
- `new_direction` — the direction narrative after the shift.
- `created_at` — when the shift was recorded.

**Relationships.**
- DirectionEvent **N:1** ProjectIntent (`intent_id`).
- DirectionEvent **N:1** Source (`trigger_source_id`) — the artifact that triggered it.

### Source

**Purpose.** An ingested client artifact in any form — the cited, preserved origin of every
extracted requirement.

**Key fields.**
- `id` — primary key.
- `type` — artifact type (`pdf` / `docx` / `img` / `transcript` / …).
- `original blob` — the preserved original file/binary.
- `parsed text` — normalized text extracted during ingestion.
- `received_at` — when the artifact arrived.
- `channel` — how it arrived (upload / email / connector, etc.).

**Relationships.**
- Source **1:N** Extraction — many requirement candidates are pulled from one source
  (`Extraction.source_id`).
- Source **1:N** DirectionEvent — a source may trigger direction shifts (`trigger_source_id`).
- Source **1:N** ClarificationQuestion (as answer origin) — an answer can arrive as a source
  (`ClarificationQuestion.answer_source_id`).
- Source is a clustering dimension via `ClusterTag` (`dimension = source`).

### Extraction

**Purpose.** One requirement candidate pulled from a Source — the raw, pre-baseline output of the
LLM extraction pass, before change detection decides if it is New/Changed/Unchanged/Removed.

**Key fields.**
- `id` — primary key.
- `source_id` — FK to the originating Source.
- `source_span` — the exact citation (span) within the source.
- `raw_text` — the original prose snippet.
- `ears_text` — the requirement in EARS ("the system shall…") syntax.
- `user_story` — the user-story rendering.
- `acceptance_criteria` — Given/When/Then acceptance criteria.
- `confidence` — extraction confidence.

**Relationships.**
- Extraction **N:1** Source (`source_id`).
- Extraction provides **evidence** for ChangeProposals — `ChangeProposal.evidence` references
  one or more `extraction_ids` (**M:N** in spirit, via the evidence list).

### Requirement

**Purpose.** An agreed/tracked requirement — the living record. This is the central entity the
state machine, versioning, and traceability graph revolve around.

**Key fields.**
- `id` (REQ-key) — primary key, the human-facing REQ identifier.
- `parent_req_id?` — optional FK to a parent Requirement (nesting; a large requirement contains
  inner ones).
- `title` — short name.
- `current_text` (EARS) — the current agreed text in EARS form.
- `source_lang` — the original language of the requirement.
- `canonical_lang` — the canonical working language (English by default).
- `text_by_lang{}` — per-language renderings (preserves original for citation, renders a
  consistent view per reader's language).
- `status` — workflow state (Draft / Ready / NeedsDetail / Vague / InProgress / Done — see §5).
- `readiness` — the quality-gate verdict (ready / needs-detail / vague).
- `current_version_id` — FK to the RequirementVersion that is the current head.

**Relationships.**
- Requirement **N:1** Requirement (self, `parent_req_id`) — nesting; **1:N** in the other
  direction (a parent has many children).
- Requirement **1:N** RequirementVersion — many immutable snapshots; one is the head
  (`current_version_id`).
- Requirement **1:N** RequirementLink (as `from_req_id`) — the M:N graph edges originate here.
- Requirement **1:N** ClusterTag — many dimension labels.
- Requirement **1:N** QualityFinding — many smell/ambiguity hits.
- Requirement participates in **Conflict** (as `req_a` or `req_b`).
- Requirement **0..1:N** ChangeProposal — a proposal may target an existing requirement
  (`requirement_id?`, null for New).
- Requirement **1:N** TraceLink — links out to code/commits/tests/issues.

### Component

**Purpose.** A shared element (data entity, UI element, logic unit, or API) reused across
requirements. Detected when the same element is referenced from multiple requirements, then
promoted and flagged shared so it is built once and its change blast-radius is known.

**Key fields.**
- `id` — primary key.
- `kind` — `data` / `ui` / `logic` / `api`.
- `name` — the component's name.
- `canonical_description` — the agreed description of the element.
- `owner_feature_id?` — optional FK to the Feature that owns it.

**Relationships.**
- Component **N:1** Feature (optional, `owner_feature_id`).
- Component **M:N** Requirement — many requirements consume a component and a requirement uses
  many components, via `RequirementLink` (`target_type = component`, `relation = uses` / `shares`).
- Component is a clustering dimension via `ClusterTag` (`dimension = component`).

### RequirementLink

**Purpose.** The many-to-many edge that makes the structure a graph. A single, uniform edge type
that connects a requirement to a feature, a component, or another requirement — with a typed
relation.

**Key fields.**
- `id` — primary key.
- `from_req_id` — FK to the source Requirement.
- `target_type` — `feature` / `component` / `requirement` (what the edge points at).
- `target_id` — the id of the target entity (polymorphic by `target_type`).
- `relation` — `implements` / `uses` / `shares` / `depends-on` / `duplicates`.

**Relationships.**
- RequirementLink **N:1** Requirement via `from_req_id`.
- RequirementLink **N:1** {Feature | Component | Requirement} via (`target_type`, `target_id`).
- This entity is the M:N association between Requirement and Feature/Component/Requirement; the
  community-detection clustering runs over the graph these edges define.

### ClusterTag

**Purpose.** A dimension label enabling multi-dimensional clustering — the same requirement can
sit in several clusters at once, so the corpus can be sliced/visualized along whichever dimension a
question needs rather than one fixed taxonomy.

**Key fields.**
- `id` — primary key.
- `requirement_id` — FK to the tagged Requirement.
- `dimension` — `goal` / `feature` / `data-entity` / `screen` / `component` / `source`.
- `value` — the specific cluster value within that dimension.

**Relationships.**
- ClusterTag **N:1** Requirement (`requirement_id`).
- A requirement has **1:N** ClusterTags across the dimensions; each `(dimension, value)` places it
  in one cluster of that facet.

### RequirementVersion

**Purpose.** An immutable snapshot of a requirement's text — the append-only history that
guarantees nothing is lost. Every approved change writes one.

**Key fields.**
- `id` — primary key.
- `requirement_id` — FK to the Requirement this version belongs to.
- `text` — the requirement text at this version.
- `author` — `ai` or `human` (who authored this version).
- `reason` — why the change was made.
- `created_at` — when it was written.
- `supersedes_id?` — FK to the prior RequirementVersion this one replaces (the version chain).

**Relationships.**
- RequirementVersion **N:1** Requirement (`requirement_id`).
- RequirementVersion **N:1** RequirementVersion (self, `supersedes_id`) — forms the immutable
  version chain.
- `Requirement.current_version_id` points at the current head version.

### ChangeProposal

**Purpose.** An AI-detected change awaiting a human verdict — the unit of the review queue. The AI
proposes; nothing mutates the baseline until a human approves/edits.

**Key fields.**
- `id` — primary key.
- `requirement_id?` — FK to the affected Requirement (null when kind is New).
- `kind` — `New` / `Changed` / `Removed`.
- `before` — the prior text (for Changed/Removed).
- `after` — the proposed text (for New/Changed).
- `evidence` (extraction_ids) — the Extraction(s) backing the proposal.
- `diff` — the before/after diff.
- `status` — `pending` / `approved` / `edited` / `rejected`.
- `reviewer` — who decided.
- `decided_at` — when the verdict was made.

**Relationships.**
- ChangeProposal **N:1** Requirement (optional, `requirement_id`).
- ChangeProposal references Extraction(s) as evidence (**M:N** via `evidence` / `extraction_ids`).
- On approval a ChangeProposal results in a new RequirementVersion (the commit).

### QualityFinding

**Purpose.** A single smell / ambiguity / incompleteness hit produced by the readiness linter
(requirements-smells + INVEST + LLM reviewer), with the precise span and a rewrite suggestion.

**Key fields.**
- `id` — primary key.
- `requirement_id` — FK to the Requirement.
- `rule` — which rule fired (e.g. subjective, ambiguous, non-verifiable, vague).
- `severity` — how serious.
- `span` — the exact text span that triggered it.
- `suggestion` — a rewrite suggestion.

**Relationships.**
- QualityFinding **N:1** Requirement (`requirement_id`).
- Findings drive the requirement's `readiness` verdict and thus its eligibility for `Ready`.

### Conflict

**Purpose.** Two requirements that contradict each other — including a new requirement that
conflicts with an already-agreed one. Surfaced as a pair with an explanation.

**Key fields.**
- `id` — primary key.
- `req_a` — FK to the first Requirement.
- `req_b` — FK to the second Requirement.
- `type` — the contradiction type.
- `explanation` — why they conflict.
- `similarity` — the embedding similarity that flagged the candidate pair.
- `status` — `open` / `resolved`.

**Relationships.**
- Conflict **N:1** Requirement twice (`req_a`, `req_b`) — a many-to-many self-association of
  Requirement realized as a conflict record.
- An **open** Conflict blocks both requirements from entering `Ready`/`InProgress` (§5).

### ClarificationQuestion

**Purpose.** A client-facing question auto-drafted for any vague/incomplete requirement, detected
conflict, or intent↔detail gap. Generated in the client's language and tracked until answered;
answers fold back into the baseline.

**Key fields.**
- `id` — primary key.
- `text` — the question.
- `affects[]` — the requirement(s)/items the question affects.
- `status` — `draft` / `sent` / `answered`.
- `answer_source_id?` — FK to the Source that carries the answer.

**Relationships.**
- ClarificationQuestion **M:N** Requirement via `affects[]` — a question can affect several
  requirements and a requirement can have several questions.
- ClarificationQuestion **N:1** Source via `answer_source_id` (the answer's origin).
- An **unanswered blocking** question prevents its affected requirement(s) from entering
  `Ready`/`InProgress` (§5).

### TraceLink

**Purpose.** A requirement ↔ code/commit/test/issue link — the bottom of the intent→code roll-up,
making the traceability matrix and "does this code meet REQ-x?" possible.

**Key fields.**
- `id` — primary key.
- `requirement_id` — FK to the Requirement.
- `target_type` — the kind of artifact (code / commit / test / issue).
- `target_ref` — the reference to that artifact.
- `created_by` — who/what created the link.

**Relationships.**
- TraceLink **N:1** Requirement (`requirement_id`).
- A requirement has **1:N** TraceLinks; these are the leaves of the roll-up tree.

---

## 3. Entity-relationship diagram

```mermaid
erDiagram
    ProjectIntent ||--o{ Goal : "has"
    ProjectIntent ||--o{ DirectionEvent : "logs"
    Goal ||--o{ Feature : "groups"
    Feature ||--o{ Component : "owns (optional)"
    Source ||--o{ Extraction : "yields"
    Source ||--o{ DirectionEvent : "triggers"
    Source ||--o{ ClarificationQuestion : "answers"

    Requirement ||--o{ Requirement : "nests (parent_req_id)"
    Requirement ||--o{ RequirementVersion : "has versions"
    RequirementVersion ||--o{ RequirementVersion : "supersedes"
    Requirement ||--o{ RequirementLink : "originates"
    Requirement ||--o{ ClusterTag : "tagged"
    Requirement ||--o{ QualityFinding : "has findings"
    Requirement ||--o{ TraceLink : "traces to code"
    Requirement ||--o{ ChangeProposal : "proposed for"
    Requirement ||--o{ Conflict : "as req_a"
    Requirement ||--o{ Conflict : "as req_b"

    Extraction ||--o{ ChangeProposal : "evidences"

    RequirementLink }o--|| Feature : "target (feature)"
    RequirementLink }o--|| Component : "target (component)"
    RequirementLink }o--|| Requirement : "target (requirement)"

    ProjectIntent {
        uuid id PK
        text vision_summary
        text current_direction
        float confidence
        timestamptz updated_at
    }
    Goal {
        uuid id PK
        uuid intent_id FK
        text title
        text description
        text priority
        text status
        jsonb source_evidence
    }
    Feature {
        uuid id PK
        uuid goal_id FK
        text title
        text description
        text status
        float pct_complete
    }
    DirectionEvent {
        uuid id PK
        uuid intent_id FK
        text summary
        uuid trigger_source_id FK
        text prev_direction
        text new_direction
        timestamptz created_at
    }
    Source {
        uuid id PK
        text type
        bytea original_blob
        text parsed_text
        timestamptz received_at
        text channel
    }
    Extraction {
        uuid id PK
        uuid source_id FK
        text source_span
        text raw_text
        text ears_text
        text user_story
        text acceptance_criteria
        float confidence
    }
    Requirement {
        text id PK "REQ-key"
        text parent_req_id FK
        text title
        text current_text
        text source_lang
        text canonical_lang
        jsonb text_by_lang
        text status
        text readiness
        uuid current_version_id FK
    }
    Component {
        uuid id PK
        text kind
        text name
        text canonical_description
        uuid owner_feature_id FK
    }
    RequirementLink {
        uuid id PK
        text from_req_id FK
        text target_type
        text target_id
        text relation
    }
    ClusterTag {
        uuid id PK
        text requirement_id FK
        text dimension
        text value
    }
    RequirementVersion {
        uuid id PK
        text requirement_id FK
        text text
        text author
        text reason
        timestamptz created_at
        uuid supersedes_id FK
    }
    ChangeProposal {
        uuid id PK
        text requirement_id FK
        text kind
        text before
        text after
        jsonb evidence
        text diff
        text status
        text reviewer
        timestamptz decided_at
    }
    QualityFinding {
        uuid id PK
        text requirement_id FK
        text rule
        text severity
        text span
        text suggestion
    }
    Conflict {
        uuid id PK
        text req_a FK
        text req_b FK
        text type
        text explanation
        float similarity
        text status
    }
    ClarificationQuestion {
        uuid id PK
        text text
        jsonb affects
        text status
        uuid answer_source_id FK
    }
    TraceLink {
        uuid id PK
        text requirement_id FK
        text target_type
        text target_ref
        text created_by
    }
```

> Note on `RequirementLink`: its `target_id` is polymorphic — resolved against Feature, Component,
> or Requirement depending on `target_type`. The three `}o--||` relations above express that one
> edge points at exactly one of those targets; they are not three separate FK columns.

---

## 4. The two structural views

The same graph supports two complementary views. Neither is the "true" shape — each is obtained by
following a chosen set of relations.

### 4.1 The intent → code roll-up tree

The primary hierarchy is:

```
ProjectIntent → Goal → Feature → Requirement → TraceLink (code / commit / test / issue)
```

- `ProjectIntent → Goal` via `Goal.intent_id`.
- `Goal → Feature` via `Feature.goal_id`.
- `Feature → Requirement` via `RequirementLink` (`target_type = feature`, `relation = implements`).
- `Requirement → TraceLink` via `TraceLink.requirement_id`.

In addition, **requirements nest**: `Requirement.parent_req_id` lets a large requirement contain
inner requirements, so the tree has depth within the requirement layer too. Following this chain
top-down answers "what is the client building, and how far along is each goal/feature?";
following it bottom-up answers "which goal does this commit/test ultimately serve?".

### 4.2 The graph view

The tree above is just one relation through a denser graph. `RequirementLink` provides M:N edges
from a requirement to features, components, and other requirements, typed by `relation`:

- `implements` — requirement realizes a feature.
- `uses` — requirement consumes a shared component.
- `shares` — requirement shares a component with other consumers (the flagged-shared case).
- `depends-on` — requirement depends on another requirement.
- `duplicates` — requirement duplicates another requirement.

Because a requirement can attach to many features, use many components, and depend on/duplicate
many requirements, the structure is a graph. This is what answers cross-cutting questions like
"everything that touches the *last-purchase* component" and reveals a change's full blast radius —
every consumer linked via `uses`/`shares` to a Component.

### 4.3 Multi-dimensional clustering (`ClusterTag`)

A requirement is not confined to one taxonomy. `ClusterTag` lets the same requirement sit in
several clusters at once, one per dimension:

| Dimension | Cluster value example |
|---|---|
| `goal` | the goal it serves |
| `feature` | the feature it belongs to |
| `data-entity` | the data entity it concerns |
| `screen` | the UI screen it appears on |
| `component` | the shared component it touches |
| `source` | the document it came from |

So the corpus can be sliced/visualized along whichever dimension a question needs. Community
detection (Leiden over the `RequirementLink` graph) plus these `ClusterTag` facets produce the
re-sliceable views the UI renders — by goal, by feature, by data-entity, by screen, by component,
or by source — without committing to one fixed hierarchy.

---

## 5. The Requirement state machine

A requirement starts as `Draft`. The quality gate evaluates it and routes it to `Ready`,
`NeedsDetail`, or `Vague`. Only a `Ready` requirement can move into work: `Ready → InProgress →
Done`. `NeedsDetail` and `Vague` requirements loop back through clarification and re-evaluation
until the gate passes them.

**The hard gate (enforced in code, not by convention):** a requirement with an **open Conflict**
or an **unanswered blocking ClarificationQuestion** cannot enter `Ready` or `InProgress`. This is
the "vague ≠ buildable" rule — a vague requirement is never silently passed downstream; it is
either clarified or it stays blocked.

**Every transition is an audited event.** State changes are recorded as events, giving a full
audit trail of how each requirement moved through the lifecycle.

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Ready : quality gate passes\n(no open Conflict,\nno unanswered blocking question)
    Draft --> NeedsDetail : quality gate — incomplete
    Draft --> Vague : quality gate — ambiguous

    NeedsDetail --> Draft : clarified / edited → re-evaluate
    Vague --> Draft : clarified / edited → re-evaluate

    Ready --> InProgress : work begins
    InProgress --> Done : completed

    Ready --> NeedsDetail : new finding / change reopens
    Ready --> Vague : new finding / conflict reopens
    InProgress --> NeedsDetail : new finding / change reopens

    note right of Ready
        Gate guard: an open Conflict or an
        unanswered blocking question blocks
        entry to Ready / InProgress.
        Every transition is an audited event.
    end note

    Done --> [*]
```

---

## 6. How change flows produce immutable versions

The change lifecycle keeps the AI and the human in their lanes: **the AI proposes, the human
commits.**

1. **Detect.** The semantic change-detection pass compares each new `Extraction` against the
   baseline and emits a `ChangeProposal` (`kind = New / Changed / Removed`) carrying the
   `before`/`after`, a `diff`, and `evidence` pointing at the originating `Extraction`(s).
2. **Review.** The proposal lands in the human review queue with its cited source, diff, quality
   findings, and any conflicts. The reviewer **approves / edits / rejects** (batch approval of a
   whole document's worth of proposals is the primary workflow, with per-item override). The
   proposal's `status` moves to `approved` / `edited` / `rejected` with `reviewer` and
   `decided_at` recorded.
3. **Commit.** Approval (or an approved edit) writes a **new immutable `RequirementVersion`** —
   its `author` (`ai`/`human`), `reason`, `created_at`, and `supersedes_id` (the prior head)
   recorded — and advances `Requirement.current_version_id` to it. **Nothing else mutates the
   baseline.** Prior versions are retained forever, so the "why did this change" trail is never
   lost.

Because every committed change is a new version rather than an in-place edit, the version chain
(`supersedes_id`) is a complete, immutable history of each requirement, and the `ChangeProposal`
record preserves the proposal, its evidence, and the human verdict that produced each version.
