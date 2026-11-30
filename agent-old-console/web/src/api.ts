export type RunEvent = {
  n?: number;
  kind: string;
  at?: string;
  status?: string;
  agent?: string;
  model?: string;
  tool?: string;
  detail?: string;
  output?: string;
  command?: string;
  prompt?: string;
  project_dir?: string;
};

export type RunMeta = {
  id: string;
  status: string;
  prompt: string;
  project_dir: string;
  model: string;
  mode?: string;
};

const base = "";

export async function getHealth() {
  const r = await fetch(`${base}/api/health`);
  return r.json();
}

export async function getRuns() {
  const r = await fetch(`${base}/api/runs`);
  return r.json();
}

export async function getRun(id: string) {
  const r = await fetch(`${base}/api/runs/${id}`);
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ meta: RunMeta; events: RunEvent[]; event_count: number }>;
}

export async function getExamples() {
  const r = await fetch(`${base}/api/examples`);
  return r.json() as Promise<{ title: string; prompt: string }[]>;
}

export async function startRun(body: {
  prompt: string;
  project_dir: string;
  model?: string;
  mode?: string;
}) {
  const r = await fetch(`${base}/api/runs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<RunMeta>;
}

export async function approveRun(id: string) {
  const r = await fetch(`${base}/api/runs/${id}/approve`, { method: "POST" });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function denyRun(id: string) {
  const r = await fetch(`${base}/api/runs/${id}/deny`, { method: "POST" });
  return r.json();
}
