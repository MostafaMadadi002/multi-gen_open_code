import { ChildProcessWithoutNullStreams, spawn } from "child_process";
import { EventEmitter } from "events";
import * as fs from "fs";

export type JsonRpcId = number | string;

export interface JsonRpcRequest {
  jsonrpc: "2.0";
  id?: JsonRpcId;
  method: string;
  params?: unknown;
}

export interface JsonRpcResponse {
  jsonrpc: "2.0";
  id?: JsonRpcId;
  result?: unknown;
  error?: { code: number; message: string; data?: unknown };
  method?: string;
  params?: unknown;
}

type Pending = {
  resolve: (value: unknown) => void;
  reject: (err: Error) => void;
};

export class AcpClient extends EventEmitter {
  private proc: ChildProcessWithoutNullStreams | null = null;
  private buffer = "";
  private nextId = 1;
  private pending = new Map<JsonRpcId, Pending>();
  private alive = false;

  get connected(): boolean {
    return this.alive && !!this.proc && !this.proc.killed;
  }

  async start(opencodePath: string, cwd: string): Promise<void> {
    if (this.connected) {
      return;
    }
    if (!fs.existsSync(opencodePath)) {
      throw new Error(`opencode.exe not found: ${opencodePath}`);
    }

    this.proc = spawn(opencodePath, ["acp"], {
      cwd,
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
      env: { ...process.env },
    });
    this.alive = true;

    this.proc.stdout.setEncoding("utf8");
    this.proc.stderr.setEncoding("utf8");

    this.proc.stdout.on("data", (chunk: string) => this.onStdout(chunk));
    this.proc.stderr.on("data", (chunk: string) => {
      this.emit("stderr", chunk);
    });
    this.proc.on("exit", (code, signal) => {
      this.alive = false;
      this.rejectAll(new Error(`ACP process exited (code=${code}, signal=${signal})`));
      this.emit("exit", { code, signal });
    });
    this.proc.on("error", (err) => {
      this.alive = false;
      this.emit("error", err);
    });

    const init = (await this.request("initialize", {
      protocolVersion: 1,
      clientInfo: { name: "agent-ide", version: "0.1.0" },
      clientCapabilities: {
        fs: { readTextFile: true, writeTextFile: true },
      },
    })) as { protocolVersion?: number; agentInfo?: unknown };

    this.notify("initialized", {});
    this.emit("initialized", init);
  }

  async stop(): Promise<void> {
    if (!this.proc) {
      return;
    }
    const proc = this.proc;
    this.proc = null;
    this.alive = false;
    this.rejectAll(new Error("ACP disconnected"));
    try {
      proc.stdin.end();
    } catch {
      /* ignore */
    }
    if (!proc.killed) {
      proc.kill();
    }
  }

  request(method: string, params?: unknown): Promise<unknown> {
    if (!this.proc || !this.alive) {
      return Promise.reject(new Error("ACP not connected"));
    }
    const id = this.nextId++;
    const payload: JsonRpcRequest = {
      jsonrpc: "2.0",
      id,
      method,
      params: params ?? {},
    };
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.write(payload);
    });
  }

  notify(method: string, params?: unknown): void {
    this.write({ jsonrpc: "2.0", method, params: params ?? {} });
  }

  private write(msg: JsonRpcRequest): void {
    if (!this.proc?.stdin.writable) {
      throw new Error("ACP stdin not writable");
    }
    this.proc.stdin.write(JSON.stringify(msg) + "\n");
  }

  private onStdout(chunk: string): void {
    this.buffer += chunk;
    let idx: number;
    while ((idx = this.buffer.indexOf("\n")) >= 0) {
      const line = this.buffer.slice(0, idx).trim();
      this.buffer = this.buffer.slice(idx + 1);
      if (!line) {
        continue;
      }
      let msg: JsonRpcResponse;
      try {
        msg = JSON.parse(line) as JsonRpcResponse;
      } catch {
        this.emit("parseError", line);
        continue;
      }

      if (msg.id !== undefined && (msg.result !== undefined || msg.error)) {
        const pend = this.pending.get(msg.id);
        if (pend) {
          this.pending.delete(msg.id);
          if (msg.error) {
            pend.reject(
              new Error(
                `ACP ${msg.error.message}${
                  msg.error.data ? ` (${JSON.stringify(msg.error.data)})` : ""
                }`
              )
            );
          } else {
            pend.resolve(msg.result);
          }
        }
        continue;
      }

      if (msg.method) {
        this.emit("notification", msg);
        if (msg.method === "session/update") {
          this.emit("session/update", msg.params);
        }
      }
    }
  }

  private rejectAll(err: Error): void {
    for (const [, pend] of this.pending) {
      pend.reject(err);
    }
    this.pending.clear();
  }
}
