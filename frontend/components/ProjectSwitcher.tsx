"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { createProject, fetchProjects, type Project } from "@/lib/api";

// Project switcher — lists projects from /api/projects, links to each review queue, and lets you
// create a new project inline.
export default function ProjectSwitcher() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);

  async function load() {
    try {
      setProjects(await fetchProjects());
      setError(null);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function onCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setCreating(true);
    try {
      await createProject(name.trim());
      setName("");
      await load();
    } catch (e) {
      setError(String(e));
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="grid gap-5">
      <form onSubmit={onCreate} className="flex gap-2">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="New project name…"
          className="flex-1 rounded-lg border border-border bg-transparent px-3 py-2 text-sm"
        />
        <button
          disabled={creating}
          className="rounded-lg bg-foreground px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
        >
          {creating ? "Creating…" : "Create project"}
        </button>
      </form>

      {loading && <p className="opacity-60">Loading projects…</p>}
      {error && (
        <p className="text-sm text-red-500">
          API error ({error}). Is the API reachable at <code>/api/projects</code>?
        </p>
      )}
      {!loading && projects.length === 0 && (
        <p className="opacity-60">No projects yet — create one above.</p>
      )}

      <ul className="grid gap-3">
        {projects.map((p) => (
          <li key={p.id} className="rounded-lg border border-border p-4">
            <Link href={`/projects/${p.id}/review`} className="font-medium hover:underline">
              {p.name}
            </Link>
            <span className="ml-2 text-sm opacity-60">/{p.slug}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
