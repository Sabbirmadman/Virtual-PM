"use client";

import { use, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  approveProposal,
  createSource,
  fetchProposals,
  fetchRequirements,
  rejectProposal,
  uploadSource,
  type Proposal,
  type Requirement,
} from "@/lib/api";

// Review-queue page — the human-in-the-loop heart. Paste client text to trigger the
// ingest→extract→intelligence pipeline, watch ChangeProposals appear, then approve/reject them.
// Approved proposals become tracked Requirements (shown on the right).
export default function ReviewQueuePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [requirements, setRequirements] = useState<Requirement[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [polling, setPolling] = useState(false);

  const load = useCallback(async () => {
    try {
      const [p, r] = await Promise.all([fetchProposals(id), fetchRequirements(id)]);
      setProposals(p);
      setRequirements(r);
      setError(null);
    } catch (e) {
      setError(String(e));
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  // Poll for a while after submitting text, since the worker processes asynchronously.
  useEffect(() => {
    if (!polling) return;
    let n = 0;
    const t = setInterval(async () => {
      n += 1;
      await load();
      if (n >= 30) setPolling(false);
    }, 2000);
    return () => clearInterval(t);
  }, [polling, load]);

  async function onSubmitText(e: React.FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    try {
      await createSource(id, text.trim());
      setText("");
      setPolling(true);
      await load();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  async function onUploadFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    try {
      await uploadSource(id, file);
      setPolling(true);
      await load();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  }

  async function decide(p: Proposal, action: "approve" | "reject") {
    try {
      if (action === "approve") await approveProposal(id, p.id);
      else await rejectProposal(id, p.id);
      await load();
    } catch (e) {
      setError(String(e));
    }
  }

  const pending = proposals.filter((p) => p.status === "pending");

  return (
    <section className="grid gap-6">
      <div>
        <Link href="/" className="text-sm opacity-60 hover:opacity-100">
          ← Projects
        </Link>
        <h1 className="mb-1 mt-2 text-2xl font-semibold">Review queue</h1>
        <p className="text-sm opacity-60">Project {id}</p>
      </div>

      <form onSubmit={onSubmitText} className="grid gap-2">
        <label className="text-sm opacity-70">
          Paste client input (a spec, an email, meeting notes…)
        </label>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={4}
          placeholder="e.g. We need an online store where customers can browse products, add to cart, and pay by card…"
          className="w-full rounded-lg border border-border bg-transparent p-3 text-sm"
        />
        <div className="flex items-center gap-3">
          <button
            disabled={busy}
            className="rounded-lg bg-foreground px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
          >
            {busy ? "Submitting…" : "Extract requirements"}
          </button>
          <label className="cursor-pointer rounded-lg border border-border px-4 py-2 text-sm">
            Upload file…
            <input
              type="file"
              onChange={onUploadFile}
              className="hidden"
              accept=".txt,.md,.markdown,.html,.htm,.pdf,.docx,.doc,.vtt,.srt,.png,.jpg,.jpeg"
            />
          </label>
          <button
            type="button"
            onClick={load}
            className="rounded-lg border border-border px-4 py-2 text-sm"
          >
            Refresh
          </button>
          {polling && <span className="text-xs opacity-60">Processing… auto-refreshing</span>}
        </div>
        <p className="text-xs opacity-50">
          Text/Markdown/HTML files extract immediately. PDF/DOCX/image parsing activates with the
          multimodal worker (Wave 2).
        </p>
      </form>

      {error && <p className="text-sm text-red-500">API error: {error}</p>}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Pending proposals */}
        <div>
          <h2 className="mb-3 text-lg font-semibold">
            Pending proposals <span className="opacity-50">({pending.length})</span>
          </h2>
          {pending.length === 0 && <p className="opacity-60">No pending proposals.</p>}
          <ul className="grid gap-4">
            {pending.map((p) => (
              <li key={p.id} className="rounded-lg border border-border p-4">
                <div className="mb-2 flex items-center gap-2">
                  <span className="rounded bg-muted px-2 py-0.5 text-xs uppercase">{p.kind}</span>
                  <span className="text-xs opacity-60">{p.status}</span>
                </div>
                <div className="grid gap-2 text-sm md:grid-cols-2">
                  <div>
                    <div className="mb-1 text-xs opacity-60">Before</div>
                    <pre className="whitespace-pre-wrap rounded bg-muted p-2">{p.before ?? "—"}</pre>
                  </div>
                  <div>
                    <div className="mb-1 text-xs opacity-60">After</div>
                    <pre className="whitespace-pre-wrap rounded bg-muted p-2">{p.after ?? "—"}</pre>
                  </div>
                </div>
                <div className="mt-3 flex gap-2">
                  <button
                    onClick={() => decide(p, "approve")}
                    className="rounded bg-foreground px-3 py-1 text-sm text-background"
                  >
                    Approve
                  </button>
                  <button
                    onClick={() => decide(p, "reject")}
                    className="rounded border border-border px-3 py-1 text-sm"
                  >
                    Reject
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </div>

        {/* Agreed requirements */}
        <div>
          <h2 className="mb-3 text-lg font-semibold">
            Agreed requirements <span className="opacity-50">({requirements.length})</span>
          </h2>
          {requirements.length === 0 && <p className="opacity-60">None approved yet.</p>}
          <ul className="grid gap-3">
            {requirements.map((r) => (
              <li key={r.id} className="rounded-lg border border-border p-4">
                <div className="mb-1 flex items-center gap-2">
                  <span className="font-mono text-xs opacity-70">{r.req_key}</span>
                  <span className="rounded bg-muted px-2 py-0.5 text-xs uppercase">{r.status}</span>
                  <span className="text-xs opacity-50">readiness: {r.readiness}</span>
                </div>
                <p className="text-sm">{r.current_text ?? r.title}</p>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
