# Virtual PM — Frontend

Minimal **Next.js (App Router) + Tailwind** scaffold for the AI Requirements Manager web UI.
It is intentionally small but real: a **project switcher** and a **review-queue** page that read
the backend REST API. shadcn/ui-style neutral tokens are wired via CSS variables in
`app/globals.css` and `tailwind.config.ts` (drop real shadcn components in `components/` as the UI grows).

## Pages

| Route | What it does | API it calls |
|---|---|---|
| `/` | Project switcher | `GET /api/projects` |
| `/projects/[id]/review` | Batch review queue (proposals with before/after diff) | `GET /api/projects/{id}/proposals` |

## Config

The API base URL comes from `NEXT_PUBLIC_API_BASE` (default `/api`).

- **Behind nginx (Docker):** leave it as `/api` — requests are same-origin and nginx routes
  `/api` → the FastAPI service.
- **Local dev against a local API:** set `NEXT_PUBLIC_API_BASE=http://localhost:8000/api`.

## Run locally

```bash
cd frontend
npm install
# point at a locally-running backend:
NEXT_PUBLIC_API_BASE=http://localhost:8000/api npm run dev
# open http://localhost:3000
```

## Docker

The `Dockerfile` builds in Next.js **standalone** mode (`output: "standalone"` in
`next.config.mjs`) for a small runtime image. It is built and served as the `frontend` service in
the root `docker-compose.yml` (behind nginx on port 3000, internal).

> Note: this scaffold is not wired into CI here, and `npm install` requires network access.
> Approve/Edit/Reject buttons on the review queue are placeholders — wire them to Agent C's
> proposal endpoints when those land.
