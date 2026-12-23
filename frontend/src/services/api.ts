let csrf = "";
export const setCsrf = (t: string) => { csrf = t; };

export class ApiError extends Error {
  status: number;
  code: string | null;
  scope: string | null;
  constructor(message: string, status: number, code: string | null = null, scope: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.scope = scope;
  }
}

/** Turns any FastAPI error body into a readable ApiError. `detail` may be text, an object (step-up) or a list (validation). */
export async function toError(r: Response): Promise<ApiError> {
  const body = await r.json().catch(() => ({ detail: r.statusText }));
  const d = body?.detail ?? r.statusText;
  if (Array.isArray(d)) return new ApiError(d.map((x) => x?.msg ?? String(x)).join("; "), r.status);
  if (d && typeof d === "object") return new ApiError(d.message ?? r.statusText, r.status, d.code ?? null, d.scope ?? null);
  return new ApiError(String(d), r.status);
}

export const isStepUpRequired = (e: unknown) => e instanceof ApiError && e.code === "step_up_required";

type StepUpHandler = (scope: string) => Promise<boolean>;
let stepUp: StepUpHandler | null = null;
/** The step-up dialog registers itself here; when a request needs re-authentication it is asked once and the request is retried once. */
export const setStepUpHandler = (h: StepUpHandler | null) => { stepUp = h; };

const send = (path: string, init: RequestInit) => {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (csrf) headers["x-csrf-token"] = csrf;
  return fetch(`/api/v1${path}`, { credentials: "same-origin", ...init, headers: { ...headers, ...(init.headers as object) } });
};

async function request(path: string, init: RequestInit): Promise<Response> {
  let r = await send(path, init);
  if (r.ok) return r;
  const err = await toError(r);
  if (!(isStepUpRequired(err) && stepUp && (await stepUp(err.scope ?? "")))) throw err;
  r = await send(path, init);
  if (!r.ok) throw await toError(r);
  return r;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const r = await request(path, init);
  return r.status === 204 ? (undefined as T) : ((await r.json()) as T);
}

/** Downloads a file through the same error and step-up handling (a plain link would save the JSON error as a file). */
export async function saveFile(path: string, filename: string): Promise<void> {
  const r = await request(path, { method: "GET", headers: { Accept: "*/*" } });
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export interface Profile { id: string; display_name: string; relationship_label: string | null }
export interface Doc { id: string; title: string; category: string; tags: string[]; status: string; document_date: string | null }

export async function uploadFile(profileId: string, file: File, category: string, title: string) {
  const fd = new FormData();
  fd.append("file", file); fd.append("category", category); fd.append("title", title);
  const r = await fetch(`/api/v1/profiles/${profileId}/documents/upload`, {
    method: "POST", body: fd, credentials: "same-origin", headers: csrf ? { "x-csrf-token": csrf } : {},
  });
  if (!r.ok) throw await toError(r);
  return (await r.json()) as { document_id: string; job_id: string };
}

export interface Job { job_id: string; document_id: string; stage: string; progress: number; status: string; error_category: string | null }
export interface Field {
  id: string; page: number; label: string; raw_text: string; bbox: [number, number, number, number];
  engine: string; confidence: number | null; verification_status: string; user_correction: string | null;
}
export interface DocDetail { id: string; title: string; category: string; status: string; pages: { page: number; width: number; height: number }[] }
