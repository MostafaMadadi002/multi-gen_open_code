export type KeyFile = { name: string; path: string };

export type HistoryItem = {
  id: string;
  title: string;
  state?: string;
  updated_at?: string | number;
  waiting_for_me?: string[];
  milestones_done?: number;
  milestones_total?: number;
  kind: "goal" | "session";
  directory?: string;
  project_dir?: string;
  key_files?: KeyFile[];
  run_hint?: string;
  urls?: string[];
};

export type GoalReport = {
  id: string;
  title: string;
  state?: string;
  project_dir: string;
  key_files: KeyFile[];
  run_hint: string;
  urls?: string[];
  milestones?: { index: number; title?: string; done?: boolean; evidence_session_id?: string }[];
  milestones_done?: number;
  milestones_total?: number;
};

export type HistoryResponse = {
  projects: HistoryItem[];
  sessions: HistoryItem[];
  opencode_error?: string;
};

export type FileEntry = {
  name: string;
  path: string;
  type: "dir" | "file";
  size?: number | null;
};

const base = "";
const OC = "http://127.0.0.1:4097";

export function encodeProjectPath(absPath: string): string {
  // OpenCode deep-link: base64url of Windows path with backslashes
  const bytes = new TextEncoder().encode(absPath);
  let bin = "";
  bytes.forEach((b) => {
    bin += String.fromCharCode(b);
  });
  return btoa(bin).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
}

export function projectSessionsUrl(absPath: string): string {
  return `${OC}/${encodeProjectPath(absPath)}/session`;
}

export function sessionDeepUrl(absPath: string, sessionId?: string): string {
  const root = projectSessionsUrl(absPath);
  if (!sessionId) return root;
  return `${root}/${sessionId}`;
}

export async function getHealth() {
  const r = await fetch(`${base}/api/health`);
  return r.json() as Promise<{ ok: boolean; proxy: boolean; opencode: boolean }>;
}

export async function getHistory() {
  const r = await fetch(`${base}/api/history`);
  return r.json() as Promise<HistoryResponse>;
}

export async function getGoal(id: string) {
  const r = await fetch(`${base}/api/goals/${encodeURIComponent(id)}`);
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{
    state: any;
    changelog: string;
    dir: string;
    report?: GoalReport;
    project_dir?: string;
    key_files?: KeyFile[];
    run_hint?: string;
    urls?: string[];
  }>;
}

export async function openLocal(
  path: string,
  target: "explorer" | "code" | "cursor" = "explorer",
  opts?: { line?: number }
) {
  const r = await fetch(`${base}/api/open`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path, target, line: opts?.line }),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ ok: boolean; path: string; target: string; folder?: string }>;
}

export type ChangeEntry = {
  name: string;
  rel?: string;
  path: string;
  size?: number;
  mtime?: number;
  status?: string;
};

export async function getChanges(root: string) {
  const r = await fetch(`${base}/api/changes?root=${encodeURIComponent(root)}`);
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{
    root: string;
    files: ChangeEntry[];
    changes: ChangeEntry[];
    git: { ok: boolean; entries?: ChangeEntry[]; error?: string };
  }>;
}

export async function getDiff(path: string, root?: string) {
  const q = new URLSearchParams({ path });
  if (root) q.set("root", root);
  const r = await fetch(`${base}/api/diff?${q}`);
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ path: string; kind: string; diff: string }>;
}

export async function listFiles(root: string) {
  const r = await fetch(`${base}/api/files?root=${encodeURIComponent(root)}`);
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ root: string; entries: FileEntry[] }>;
}

export async function readFile(path: string) {
  const r = await fetch(`${base}/api/file?path=${encodeURIComponent(path)}`);
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ path: string; binary: boolean; content: string }>;
}

/** Create a new OpenCode session via shell proxy (same-origin; no CORS to :4096). */
export async function createOpenCodeSession(directory: string, title?: string) {
  const r = await fetch(`${base}/api/sessions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title: title || "New session", directory }),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function deleteSession(sessionId: string) {
  const r = await fetch(`${base}/api/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ ok: boolean; deleted: string }>;
}

export async function deleteGoal(goalId: string) {
  const r = await fetch(`${base}/api/goals/${encodeURIComponent(goalId)}`, {
    method: "DELETE",
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ ok: boolean; deleted: string }>;
}

export type ChatMessage = {
  id: string;
  role: string;
  agent?: string;
  text: string;
  tools?: { tool: string; status: string }[];
  time?: number;
};

export async function getSessionMessages(sessionId: string) {
  const r = await fetch(`${base}/api/sessions/${encodeURIComponent(sessionId)}/messages`);
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ session_id: string; messages: ChatMessage[]; count: number }>;
}

export async function sendSessionMessage(
  sessionId: string,
  text: string,
  opts?: { agent?: string; modelId?: string }
) {
  const r = await fetch(`${base}/api/sessions/${encodeURIComponent(sessionId)}/message`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      text,
      agent: opts?.agent || "manager",
      model: {
        providerID: "free-proxy",
        modelID: opts?.modelId || "public-manager",
      },
    }),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export type ModelInfo = {
  id: string;
  name: string;
  upstream_model?: string;
  pinned?: boolean;
};

export async function getModels() {
  const r = await fetch(`${base}/api/models`);
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ models: ModelInfo[]; agents: { id: string; name: string }[] }>;
}

export async function approveGoal(
  goalId: string,
  opts?: { kind?: "contract" | "manual"; check_id?: string; confirm_check_id?: string }
) {
  const r = await fetch(`${base}/api/goals/${encodeURIComponent(goalId)}/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      kind: opts?.kind || "contract",
      check_id: opts?.check_id,
      confirm_check_id: opts?.confirm_check_id || opts?.check_id,
    }),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ ok: boolean; state?: string; kind: string }>;
}

