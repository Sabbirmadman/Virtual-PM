// Typed fetch helpers for the Virtual PM REST API.
//
// In Docker the browser reaches the API same-origin through nginx at /api, so the default base is
// "/api". Override with NEXT_PUBLIC_API_BASE for local dev (e.g. http://localhost:8000/api).

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/api";

export type Project = {
  id: string;
  name: string;
  slug: string;
};

export type Proposal = {
  id: string;
  requirement_id: string | null;
  kind: string;
  before: string | null;
  after: string | null;
  status: string;
  batch_id: string | null;
};

export type Requirement = {
  id: string;
  req_key: string;
  title: string;
  current_text: string | null;
  status: string;
  readiness: string;
};

async function getJSON<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`GET ${path} failed: ${res.status} ${res.statusText}`);
  return (await res.json()) as T;
}

async function postJSON<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`POST ${path} failed: ${res.status} ${res.statusText}`);
  return (await res.json()) as T;
}

// --- Projects ---
export const fetchProjects = () => getJSON<Project[]>("/projects");
export const createProject = (name: string) => postJSON<Project>("/projects", { name });

// --- Sources (pasting text or uploading a file triggers the ingest/intelligence pipeline) ---
export const createSource = (projectId: string, text: string) =>
  postJSON<{ id: string }>(`/projects/${projectId}/sources`, {
    type: "txt",
    channel: "upload",
    original_uri: text,
  });

export async function uploadSource(projectId: string, file: File): Promise<{ id: string }> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`${API_BASE}/projects/${projectId}/sources/upload`, {
    method: "POST",
    body: fd,
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`Upload failed: ${res.status} ${res.statusText}`);
  return (await res.json()) as { id: string };
}

// --- Review queue ---
export const fetchProposals = (projectId: string) =>
  getJSON<Proposal[]>(`/projects/${projectId}/proposals`);

export const approveProposal = (projectId: string, proposalId: string) =>
  postJSON(`/projects/${projectId}/proposals/${proposalId}/approve`, { reviewer: "ui" });

export const rejectProposal = (projectId: string, proposalId: string) =>
  postJSON(`/projects/${projectId}/proposals/${proposalId}/reject`, { reviewer: "ui" });

// --- Requirements (the agreed baseline) ---
export const fetchRequirements = (projectId: string) =>
  getJSON<Requirement[]>(`/projects/${projectId}/requirements`);
