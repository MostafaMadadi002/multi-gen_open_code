import * as os from "os";
import * as path from "path";
import * as vscode from "vscode";

export interface AgentIdeConfig {
  opencodePath: string;
  proxyHealthUrl: string;
  defaultModel: string;
  defaultMode: string;
  cwd: string;
}

export function getConfig(): AgentIdeConfig {
  const cfg = vscode.workspace.getConfiguration("agentIde");
  const configured = (cfg.get<string>("opencodePath") || "").trim();
  const fallback = path.join(
    process.env.APPDATA || path.join(os.homedir(), "AppData", "Roaming"),
    "npm",
    "node_modules",
    "opencode-ai",
    "bin",
    "opencode.exe"
  );

  const folder = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
  return {
    opencodePath: configured || fallback,
    proxyHealthUrl: cfg.get<string>("proxyHealthUrl") || "http://127.0.0.1:8877/health",
    defaultModel: cfg.get<string>("defaultModel") || "free-proxy/coding",
    defaultMode: cfg.get<string>("defaultMode") || "manager",
    cwd: folder || process.cwd(),
  };
}

export async function assertProxyHealthy(url: string): Promise<void> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 5000);
  try {
    const res = await fetch(url, { signal: ctrl.signal });
    if (!res.ok) {
      throw new Error(`proxy returned HTTP ${res.status}`);
    }
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    throw new Error(
      `Proxy not reachable at ${url}. Run .\\start-agent.ps1 first. (${msg})`
    );
  } finally {
    clearTimeout(timer);
  }
}
