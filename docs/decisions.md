# Architecture Decision Record — Stack Corrections

This document records four sourcing decisions made after the [tech-stack review](tech-stack.md)
verified the [Plan](../Plan.md)'s component choices against current (June 2026) sources. Each item
was flagged because the plan's stated license or maintenance assumption did not hold. Two of the
four changed the chosen technology; two are corrections of rationale only.

The governing constraint throughout: **no GPL/LGPL/AGPL (copyleft) in the production path** — only
MIT / Apache-2.0 / BSD / ISC — and a **self-hostable** stack.

| # | Item | Plan said | Reality | Decision |
|---|---|---|---|---|
| 1 | Leiden community detection | "BSD-3 / MIT" | `leidenalg`/`igraph` is **GPL-2+** | **Switch to `graspologic` (MIT)** |
| 2 | Async job queue | `arq` (MIT) | arq is **maintenance-only** | **Switch to SAQ (MIT)** |
| 3 | Graph viz, D3 rejection | "avoid D3 (GPL-3)" | D3 is **ISC/BSD-3, permissive** | **Keep Sigma.js; fix the rationale** |
| 4 | WhisperX license | "MIT" | WhisperX is **BSD-2** | **No change; correct the label** |

---

## 1. Community detection backend

**Decision: use `graspologic` (MIT) for Leiden. Fallback: NetworkX `louvain_communities` (BSD-3).**

### Problem
The plan clusters the requirement graph with the **Leiden** algorithm (chosen over Louvain because
Leiden *guarantees internally well-connected communities* — Louvain can produce communities that
are internally disconnected). But the standard Leiden implementation, **`leidenalg`**, is built on
**`python-igraph`**, whose C core and binding are **GPL-2-or-later**. That is copyleft in the
production path — a direct violation of the licensing rule.

`leidenalg` itself is GPL-3+. NetworkX's own `nx.community.leiden_communities` does not help: as of
NetworkX 3.6 it is a **dispatch-only stub** that raises unless a backend (cugraph, or a GPL one) is
installed.

### Options evaluated

| Option | License | Real Leiden? | Verdict |
|---|---|---|---|
| `leidenalg` + python-igraph | **GPL-2/3+** | Yes (gold standard) | ❌ Disqualified — copyleft |
| igraph built-in `community_leiden` | **GPL-2+** | Yes | ❌ Same GPL problem |
| **`graspologic` / `graspologic-native`** | **MIT** | **Yes (native Rust, CWTS reference)** | ✅ **Chosen** |
| NetworkX `louvain_communities` | BSD-3 | No (Louvain) | ✅ Acceptable fallback |
| `cdlib` (for Leiden) | BSD-2 wrapper, **pulls GPL `leidenalg`** | Yes | ❌ Reintroduces GPL |
| `cugraph` Leiden | Apache-2.0 | Yes | ❌ License fine, but needs GPU — over-engineering at this scale |
| `python-louvain` (taynaud) | BSD-3 | No (Louvain) | ⚠️ Redundant — NetworkX already ships Louvain |
| graphology-communities-louvain (JS) | MIT | No (Louvain) | ⚠️ Client-side only; adds an architectural seam |
| `esclear/louvain-leiden` | **EUPL-1.2**, unmaintained | Yes | ❌ Copyleft + pedagogical, not production |

### Rationale
**`graspologic.partition.leiden()`** is a **native Rust Leiden** (`graspologic-native`, via PyO3),
ported directly from the **CWTS `networkanalysis`** reference — the Leiden authors' own code — and
is *not* a wrapper around GPL `leidenalg`/igraph. It is the same Leiden engine **Microsoft GraphRAG**
uses. It is **MIT**, actively maintained (`graspologic-native` v1.3.1, Jun 2026), runs **CPU-only**,
ships prebuilt wheels, and ingests the existing NetworkX graph directly. So it gives **real Leiden
quality with zero GPL exposure** — exactly the property the plan wanted from Leiden in the first
place.

The **NetworkX `louvain_communities` fallback** (BSD-3, already a dependency) is the no-install
safety net: accept a marginal quality drop and the occasional internally-disconnected community.

### Consequences
- One new dependency (`graspologic`); no GPU, no C toolchain.
- **Do not** add `cdlib` for Leiden — its `leiden` path drags in GPL `leidenalg`+igraph. (Its other
  algorithms are BSD-2 clean, but there's no reason to take it on.)
- Keep the clustering call behind a thin interface so Louvain ↔ Leiden is a one-line swap.

---

## 2. Async job queue

**Decision: switch from `arq` to SAQ (MIT). Fallback: Taskiq (MIT).**

### Problem
The plan picked **arq** for the async, IO/LLM-bound background work (ingestion, embedding,
extraction, the nightly intelligence passes). arq is MIT and works, but its repository is now in
**maintenance-only mode** (stated in its README; infrequent bug-fix-only releases, latest v0.28.0
Apr 2026). It is also **Redis-only and polling-based**. Founding a system explicitly designed to
fan out *many concurrent LLM/IO jobs* on a frozen dependency is an avoidable liability.

### Options evaluated

| Option | License | Async-native | Maintenance | Broker | Verdict |
|---|---|---|---|---|---|
| arq | MIT | Yes | **Maintenance-only** | Redis | ⚠️ Works, but frozen |
| **SAQ** | **MIT** | **Yes** | **Active** | **Redis or Postgres** | ✅ **Chosen** |
| Taskiq | MIT | Yes | Active | Redis/RabbitMQ/NATS/Kafka | ✅ Fallback |
| Procrastinate | MIT | Yes | Active | **Postgres only** | ⚠️ Lets you drop Redis; watch PG throughput |
| Dramatiq | **LGPLv3+** | No | Active | Redis/RabbitMQ | ❌ **Disqualified — copyleft** |
| Celery | BSD-3 | **No native asyncio** (still, in 2026) | Active | Redis/RabbitMQ | ❌ Wrong fit for await-heavy work |
| RQ | BSD-3 | No (sync, fork-per-job) | Active | Redis | ❌ Sync |

### Rationale
**SAQ (Simple Async Queue)** was built explicitly as an improved arq: **async-native, MIT, actively
maintained, push-based** (lower latency than arq's polling), and it speaks **both Redis and
Postgres** — so it fits the existing Compose stack with zero new infrastructure, and keeps the door
open to dropping Redis later. It also ships a **built-in monitoring web UI**. Migrating the planned
arq design to SAQ is a near 1:1 conceptual swap.

**Taskiq** is the fallback if a richer, FastAPI-idiomatic framework (dependency-injection ergonomics,
pluggable brokers, separate cron scheduler) is preferred — at the cost of more moving parts.

### Consequences
- **Dramatiq is explicitly ruled out** (LGPLv3+) despite being a common arq alternative.
- Keep the queue interface thin (enqueue / worker-task registration / retry policy) so SAQ ↔ Taskiq
  stays swappable.
- The `redis:7.2-alpine` pin is **still required** for the BSD-3 Redis license regardless of queue —
  do not let it drift to a relicensed Redis.

---

## 3. Graph visualization — D3 rejection rationale

**Decision: keep Sigma.js 3.x + graphology (MIT). Correct the stated reason for not using D3.**

### Problem
The plan rejected **D3** "to avoid D3 (GPL-3)". That license claim is **factually wrong**: D3 is
permissively licensed — **ISC since v7, BSD-3 before** — and was never disqualified by license.

### Decision & rationale
**No technology change.** Sigma.js remains the right choice, but on the correct grounds:
Sigma.js renders on **WebGL** and handles **10k+ nodes/edges** far better than D3's SVG/Canvas
approach, which is the actual reason to prefer it for the requirement-graph view. D3 (and Cytoscape.js,
vis-network) remain perfectly valid **permissive** options for smaller or more bespoke/custom
visualizations. The correction is to the *rationale*, not the *choice*.

### Consequences
- Fix any internal note that cites "D3 is GPL" — it isn't.
- D3 stays available as a permissive option for any future small-graph or custom-chart need.

---

## 4. WhisperX license label

**Decision: no change. Correct the license label from "MIT" to "BSD-2-Clause".**

### Problem
The plan lists WhisperX as **MIT**. It is actually **BSD-2-Clause**.

### Decision & rationale
BSD-2 is **permissive and fully compliant** with the no-copyleft rule, so this changes nothing about
the choice — WhisperX (faster-whisper ASR + forced alignment, optional Pyannote diarization) stays.
Only the recorded license string is corrected.

### Consequences
- Update license inventories/SBOM to read **BSD-2** for WhisperX.
- Operational note (unchanged, not a blocker): **Pyannote diarization model weights** are gated
  behind a Hugging Face token and **CC-BY-4.0** — a runtime/access consideration, not a code-license
  one.

---

## Summary of changes to apply in the build

1. **Graph clustering:** depend on **`graspologic`** (MIT); call `graspologic.partition.leiden`;
   keep `louvain_communities` (NetworkX, BSD-3) as a configured fallback. Never ship
   `leidenalg`/`igraph`/`cdlib`-for-Leiden.
2. **Job queue:** use **SAQ** (MIT) instead of arq; keep the queue interface thin; Taskiq is the
   documented fallback; Dramatiq is forbidden (LGPL).
3. **Docs hygiene:** stop citing "D3 is GPL"; record WhisperX as **BSD-2**.

*These decisions are reflected in [tech-stack.md](tech-stack.md) (summary table + the NetworkX/Leiden
and queue sections) and should be folded back into [Plan.md](../Plan.md)'s component table when it is
next revised.*
