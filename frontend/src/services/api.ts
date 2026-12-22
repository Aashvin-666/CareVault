let csrf = "";
export const setCsrf = (t: string) => { csrf = t; };

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (csrf) headers["x-csrf-token"] = csrf;
  const r = await fetch(`/api/v1${path}`, { credentials: "same-origin", ...init, headers: { ...headers, ...(init.headers as object) } });
  if (!r.ok) throw new Error((await r.json().catch(() => ({ detail: r.statusText }))).detail ?? r.statusText);
  return r.status === 204 ? (undefined as T) : ((await r.json()) as T);
}

export interface Profile { id: string; display_name: string; relationship_label: string | null }
export interface Doc { id: string; title: string; category: string; tags: string[]; status: string; document_date: string | null }

export async function uploadFile(profileId: string, file: File, category: string, title: string) {
  const fd = new FormData();
  fd.append("file", file); fd.append("category", category); fd.append("title", title);
  const r = await fetch(`/api/v1/profiles/${profileId}/documents/upload`, {
    method: "POST", body: fd, credentials: "same-origin", headers: csrf ? { "x-csrf-token": csrf } : {},
  });
  if (!r.ok) throw new Error((await r.json().catch(() => ({ detail: r.statusText }))).detail ?? r.statusText);
  return (await r.json()) as { document_id: string; job_id: string };
}

export interface Job { job_id: string; document_id: string; stage: string; progress: number; status: string; error_category: string | null }
export interface Field {
  id: string; page: number; label: string; raw_text: string; bbox: [number, number, number, number];
  engine: string; confidence: number | null; verification_status: string; user_correction: string | null;
}
export interface DocDetail { id: string; title: string; category: string; status: string; pages: { page: number; width: number; height: number }[] }
