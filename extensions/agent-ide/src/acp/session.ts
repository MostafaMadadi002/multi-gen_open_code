import { EventEmitter } from "events";
import { AcpClient } from "./client";

export interface SessionUpdate {
  sessionId?: string;
  update?: {
    sessionUpdate?: string;
    content?: { type?: string; text?: string; path?: string };
    path?: string;
    toolCall?: unknown;
    [key: string]: unknown;
  };
}

export interface ChatChunk {
  text: string;
  kind: "agent" | "thought" | "tool" | "other";
  raw: SessionUpdate;
}

export class AcpSession extends EventEmitter {
  sessionId: string | null = null;

  constructor(private readonly client: AcpClient) {
    super();
    this.client.on("session/update", (params: SessionUpdate) => {
      this.handleUpdate(params);
    });
  }

  async create(cwd: string, model: string, mode: string): Promise<string> {
    const result = (await this.client.request("session/new", {
      cwd,
      mcpServers: [],
    })) as { sessionId?: string; sessionID?: string };

    this.sessionId = result.sessionId || result.sessionID || null;
    if (!this.sessionId) {
      throw new Error("session/new returned no sessionId");
    }

    try {
      await this.client.request("session/set_config_option", {
        sessionId: this.sessionId,
        configId: "model",
        value: model,
      });
    } catch {
      /* optional on some agents */
    }

    try {
      await this.client.request("session/set_config_option", {
        sessionId: this.sessionId,
        configId: "mode",
        value: mode,
      });
    } catch {
      /* optional */
    }

    this.emit("created", this.sessionId);
    return this.sessionId;
  }

  async prompt(text: string): Promise<unknown> {
    if (!this.sessionId) {
      throw new Error("No ACP session — connect / new session first");
    }
    return this.client.request("session/prompt", {
      sessionId: this.sessionId,
      prompt: [{ type: "text", text }],
    });
  }

  private handleUpdate(params: SessionUpdate): void {
    this.emit("update", params);
    const u = params.update;
    if (!u) {
      return;
    }

    const kind = u.sessionUpdate || "";
    if (kind === "agent_message_chunk" && u.content?.text) {
      const chunk: ChatChunk = { text: u.content.text, kind: "agent", raw: params };
      this.emit("chunk", chunk);
      return;
    }
    if (kind === "agent_thought_chunk" && u.content?.text) {
      this.emit("chunk", { text: u.content.text, kind: "thought", raw: params } as ChatChunk);
      return;
    }

    // Capture potential write intents for Changes / Approve (best-effort)
    if (
      kind === "tool_call" ||
      kind === "tool_call_update" ||
      (u.content && (u.content.path || u.path))
    ) {
      this.emit("tool", params);
    }
  }
}
