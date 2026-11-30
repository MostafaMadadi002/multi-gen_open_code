import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  RunEvent,
  RunMeta,
  approveRun,
  denyRun,
  getExamples,
  getHealth,
  getRun,
  getRuns,
  startRun,
} from "./api";

function isRtl(text: string) {
  return /[\u0600-\u06FF]/.test(text);
}

function StatusChip({ status }: { status?: string }) {
  const s = (status || "ok").toLowerCase();
  let cls = "bg-ink-700 text-mist";
  if (s === "ok" || s === "finished" || s === "works") cls = "bg-emerald-900/50 text-accent";
  if (s === "error" || s === "denied" || s === "invalid") cls = "bg-rose-900/40 text-danger";
  if (s === "waiting" || s === "rate-limited" || s === "awaiting_approval")
    cls = "bg-amber-900/40 text-warn";
  if (s === "running") cls = "bg-sky-900/40 text-sky-300";
  return (
    <span className={`rounded px-2 py-0.5 text-xs font-medium ${cls}`} data-testid="status-chip">
      {status || "ok"}
    </span>
  );
}

function TimelineCard({ ev }: { ev: RunEvent }) {
  const [open, setOpen] = useState(ev.kind === "approval_needed" || ev.kind === "error");
  return (
    <div
      className="mb-2 rounded-md border border-ink-600 bg-ink-900 p-3"
      data-testid="timeline-card"
      data-kind={ev.kind}
    >
      <div className="flex flex-wrap items-center gap-2 text-xs text-mist">
        <span className="font-mono text-accent">#{ev.n ?? "—"}</span>
        <span className="font-semibold text-slate-100">{ev.kind}</span>
        <StatusChip status={ev.status} />
        {ev.model && <span className="font-mono">{ev.model}</span>}
        {ev.tool && <span className="rounded bg-ink-700 px-1.5">tool:{ev.tool}</span>}
      </div>
      <div className={`mt-1 text-sm rtl-auto ${isRtl(ev.detail || "") ? "text-right" : "text-left"}`}>
        {ev.detail || ev.agent || "—"}
      </div>
      {(ev.output || ev.command) && (
        <button
          className="mt-2 text-xs text-accent underline"
          onClick={() => setOpen((v) => !v)}
          type="button"
        >
          {open ? "بستن خروجی" : "نمایش خروجی"}
        </button>
      )}
      {open && (
        <pre
          className={`mt-2 max-h-48 overflow-auto rounded bg-ink-950 p-2 font-mono text-xs text-mist rtl-auto ${
            isRtl(ev.output || ev.command || "") ? "text-right" : "text-left"
          }`}
          dir="auto"
        >
          {ev.command ? `$ ${ev.command}\n` : ""}
          {ev.output || ""}
        </pre>
      )}
    </div>
  );
}

export default function App() {
  const [health, setHealth] = useState<any>(null);
  const [runs, setRuns] = useState<any[]>([]);
  const [examples, setExamples] = useState<{ title: string; prompt: string }[]>([]);
  const [prompt, setPrompt] = useState("");
  const [projectDir, setProjectDir] = useState("");
  const [activeId, setActiveId] = useState<string | null>(null);
  const [meta, setMeta] = useState<RunMeta | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [autoScroll, setAutoScroll] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const startedAt = useMemo(() => (meta ? Date.now() : null), [meta?.id]);

  const refreshRuns = useCallback(async () => {
    const list = await getRuns();
    setRuns(list);
  }, []);

  const loadRun = useCallback(async (id: string) => {
    const data = await getRun(id);
    if (data.event_count === 0 && data.meta.status === "finished") {
      throw new Error("Replay empty — invariant failed");
    }
    setActiveId(id);
    setMeta(data.meta);
    setEvents(data.events);
  }, []);

  useEffect(() => {
    getHealth().then(setHealth).catch((e) => setError(String(e)));
    getExamples().then(setExamples).catch(() => {});
    refreshRuns().catch((e) => setError(String(e)));
  }, [refreshRuns]);

  useEffect(() => {
    if (!activeId) return;
    let dead = false;
    const tick = async () => {
      try {
        const data = await getRun(activeId);
        if (dead) return;
        setMeta(data.meta);
        setEvents(data.events);
        if (["finished", "error", "denied", "aborted"].includes(data.meta.status)) {
          refreshRuns();
          return;
        }
      } catch (e) {
        if (!dead) setError(String(e));
      }
      if (!dead) window.setTimeout(tick, 800);
    };
    tick();
    return () => {
      dead = true;
    };
  }, [activeId, refreshRuns]);

  useEffect(() => {
    if (autoScroll) bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [events, autoScroll]);

  const pendingApproval = events.find((e) => e.kind === "approval_needed" && e.status === "waiting");

  async function onSubmit(e?: React.FormEvent) {
    e?.preventDefault();
    if (!prompt.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const meta = await startRun({
        prompt: prompt.trim(),
        project_dir: projectDir.trim() || ".",
        mode: "coding",
      });
      setActiveId(meta.id);
      setMeta(meta);
      await loadRun(meta.id);
      await refreshRuns();
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  }

  async function onApprove() {
    if (!activeId) return;
    setBusy(true);
    try {
      await approveRun(activeId);
      await loadRun(activeId);
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  }

  async function onDeny() {
    if (!activeId) return;
    await denyRun(activeId);
    await loadRun(activeId);
    await refreshRuns();
  }

  const keys = health?.proxy?.keys || [];
  const elapsed =
    meta && startedAt && meta.status === "running"
      ? Math.max(0, Math.round((Date.now() - startedAt) / 1000))
      : null;

  return (
    <div className="flex h-full flex-col" data-testid="app-root">
      {/* Top bar */}
      <header
        className="flex flex-wrap items-center gap-3 border-b border-ink-600 bg-ink-900/80 px-4 py-2"
        data-testid="top-bar"
      >
        <div className="text-sm font-semibold tracking-wide text-accent">Agent Console</div>
        <div className="font-mono text-xs text-mist" title={projectDir}>
          project: {projectDir || "(current)"}
        </div>
        <div className="font-mono text-xs">mode: coding</div>
        <StatusChip status={meta?.status || "idle"} />
        <div className="font-mono text-xs text-mist">steps: {events.length}</div>
        {elapsed !== null && <div className="font-mono text-xs text-mist">t+{elapsed}s</div>}
        <div className="font-mono text-xs text-mist">
          OC {health?.opencode_pin || "?"} · {health?.default_model || ""}
        </div>
      </header>

      {/* 3 columns */}
      <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[240px_1fr_300px]">
        {/* Left: history */}
        <aside className="border-l border-ink-600 bg-ink-900/40 p-3" data-testid="history-panel">
          <div className="mb-2 text-xs font-semibold text-mist">تاریخچه ران‌ها</div>
          <div className="panel-scroll space-y-2">
            {runs.length === 0 && (
              <div className="text-sm text-mist" data-testid="empty-history">
                هنوز رانی نیست.
              </div>
            )}
            {runs.map((r) => (
              <button
                key={r.id}
                type="button"
                data-testid={`run-${r.id}`}
                className={`w-full rounded border px-2 py-2 text-right text-xs ${
                  activeId === r.id ? "border-accent bg-ink-800" : "border-ink-600 bg-ink-900"
                }`}
                onClick={() => loadRun(r.id).catch((e) => setError(String(e)))}
              >
                <div className="font-mono text-[10px] text-mist">{r.id}</div>
                <div className="truncate">{r.meta?.prompt || "—"}</div>
                <div className="mt-1 flex items-center justify-between">
                  <StatusChip status={r.meta?.status} />
                  <span className="text-mist">{r.event_count} events</span>
                </div>
              </button>
            ))}
          </div>
        </aside>

        {/* Center: timeline */}
        <main className="min-h-0 border-l border-ink-600 p-3" data-testid="timeline-panel">
          <div className="mb-2 flex items-center justify-between">
            <div className="text-xs font-semibold text-mist">تایم‌لاین زنده</div>
            <button
              type="button"
              className="text-xs text-accent"
              data-testid="toggle-autoscroll"
              onClick={() => setAutoScroll((v) => !v)}
            >
              auto-scroll: {autoScroll ? "on" : "paused"}
            </button>
          </div>
          <div className="panel-scroll pr-1">
            {!activeId && (
              <div data-testid="empty-state" className="rounded-lg border border-dashed border-ink-600 p-6">
                <h2 className="mb-2 text-lg font-semibold">شروع کن</h2>
                <p className="mb-4 text-sm text-mist">
                  یک تسک بنویس یا یکی از مثال‌ها را بزن. قبل از اجرای OpenCode باید تأیید کنی.
                </p>
                <div className="flex flex-col gap-2">
                  {examples.map((ex) => (
                    <button
                      key={ex.title}
                      type="button"
                      data-testid={`example-${ex.title}`}
                      className="rounded border border-ink-600 bg-ink-900 px-3 py-2 text-right hover:border-accent"
                      onClick={() => setPrompt(ex.prompt)}
                    >
                      <div className="font-semibold">{ex.title}</div>
                      <div className="text-xs text-mist">{ex.prompt}</div>
                    </button>
                  ))}
                </div>
              </div>
            )}
            {events.map((ev, i) => (
              <TimelineCard key={`${ev.n}-${i}-${ev.kind}`} ev={ev} />
            ))}
            <div ref={bottomRef} />
          </div>
        </main>

        {/* Right: plan / health */}
        <aside className="border-l border-ink-600 bg-ink-900/40 p-3" data-testid="right-panel">
          <div className="mb-3">
            <div className="mb-1 text-xs font-semibold text-mist">پذیرش / پلن</div>
            <ul className="space-y-1 text-sm">
              <li>□ پلن و معیار پذیرش</li>
              <li>□ اجرای واقعی دستورات</li>
              <li>□ گزارش verified</li>
            </ul>
            <p className="mt-2 text-xs text-mist">(چک‌لیست کامل در M2)</p>
          </div>
          <div className="mb-3">
            <div className="mb-1 text-xs font-semibold text-mist">Provider health</div>
            <div className="space-y-1" data-testid="provider-health">
              {keys.length === 0 && <div className="text-xs text-mist">proxy offline?</div>}
              {keys.map((k: any) => (
                <div key={k.label} className="rounded border border-ink-600 bg-ink-950 px-2 py-1 text-xs">
                  <div className="flex justify-between">
                    <span className="font-mono">{k.label}</span>
                    <StatusChip status={k.status?.startsWith("cooling") ? "waiting" : k.status} />
                  </div>
                  <div className="font-mono text-mist">{k.key}</div>
                  {k.last_error && <div className="truncate text-danger">{k.last_error}</div>}
                </div>
              ))}
            </div>
          </div>
          <div>
            <div className="mb-1 text-xs font-semibold text-mist">Doctor</div>
            <div className="max-h-40 overflow-auto font-mono text-[10px] text-mist" data-testid="doctor-mini">
              {(health?.doctor?.rows || []).map((r: any) => (
                <div key={r.model}>
                  {r.model} · {r.status} · {r.key_label}
                </div>
              ))}
            </div>
          </div>
        </aside>
      </div>

      {/* Bottom input + approval */}
      <footer className="border-t border-ink-600 bg-ink-900 p-3" data-testid="composer">
        {pendingApproval && (
          <div
            className="mb-3 rounded-lg border border-warn/50 bg-amber-950/40 p-3"
            data-testid="approval-prompt"
          >
            <div className="mb-1 font-semibold text-warn">نیاز به تأیید</div>
            <div className="text-sm">{pendingApproval.detail}</div>
            <pre className="mt-2 overflow-auto rounded bg-ink-950 p-2 font-mono text-xs" dir="ltr">
              {pendingApproval.command}
            </pre>
            <div className="mt-3 flex gap-2">
              <button
                type="button"
                data-testid="approve-btn"
                className="rounded bg-accent px-4 py-2 text-sm font-semibold text-ink-950"
                onClick={onApprove}
                disabled={busy}
              >
                Approve
              </button>
              <button
                type="button"
                data-testid="deny-btn"
                className="rounded border border-danger px-4 py-2 text-sm text-danger"
                onClick={onDeny}
                disabled={busy}
              >
                Deny
              </button>
            </div>
          </div>
        )}
        {error && (
          <div className="mb-2 text-sm text-danger" data-testid="error-banner">
            {error}
          </div>
        )}
        <form className="flex flex-col gap-2 md:flex-row" onSubmit={onSubmit}>
          <input
            data-testid="project-dir"
            className="rounded border border-ink-600 bg-ink-950 px-3 py-2 font-mono text-sm md:w-72"
            placeholder="project folder path"
            value={projectDir}
            onChange={(e) => setProjectDir(e.target.value)}
            dir="ltr"
          />
          <input
            data-testid="prompt-input"
            className={`min-w-0 flex-1 rounded border border-ink-600 bg-ink-950 px-3 py-2 text-sm rtl-auto ${
              isRtl(prompt) ? "text-right" : "text-left"
            }`}
            placeholder="تسک را بنویس…"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            dir="auto"
          />
          <button
            type="submit"
            data-testid="submit-btn"
            disabled={busy || !prompt.trim()}
            className="rounded bg-accent px-5 py-2 text-sm font-semibold text-ink-950 disabled:opacity-40"
          >
            ارسال
          </button>
        </form>
      </footer>
    </div>
  );
}
