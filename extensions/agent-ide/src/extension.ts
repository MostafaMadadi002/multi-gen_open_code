import * as vscode from "vscode";
import { AcpClient } from "./acp/client";
import { AcpSession } from "./acp/session";
import { ApproveQueue } from "./approve";
import { assertProxyHealthy, getConfig } from "./config";
import { ChangesTreeProvider, registerChangesCommands } from "./ui/changesView";
import { ChatViewProvider } from "./ui/chatView";

let client: AcpClient | null = null;
let session: AcpSession | null = null;

export function activate(context: vscode.ExtensionContext): void {
  const queue = new ApproveQueue();
  const changesTree = new ChangesTreeProvider(queue);

  let chat!: ChatViewProvider;
  chat = new ChatViewProvider(context.extensionUri, {
    onConnect: (): Promise<void> => connect(chat),
    onDisconnect: (): Promise<void> => disconnect(chat),
    onNewSession: (): Promise<void> => newSession(chat),
    onSend: (text: string): Promise<void> => sendPrompt(chat, text),
  });

  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider(ChatViewProvider.viewType, chat),
    vscode.window.registerTreeDataProvider("agentIde.changes", changesTree),
    vscode.commands.registerCommand("agentIde.connect", () => connect(chat)),
    vscode.commands.registerCommand("agentIde.disconnect", () => disconnect(chat)),
    vscode.commands.registerCommand("agentIde.newSession", () => newSession(chat))
  );

  registerChangesCommands(context, queue, changesTree);

  // Expose queue for later write-intent capture (step C)
  (context as vscode.ExtensionContext & { approveQueue?: ApproveQueue }).approveQueue = queue;
}

export async function deactivate(): Promise<void> {
  if (client) {
    await client.stop();
    client = null;
    session = null;
  }
}

async function connect(chat: ChatViewProvider): Promise<void> {
  const cfg = getConfig();
  chat.setStatus("checking proxy…");
  await assertProxyHealthy(cfg.proxyHealthUrl);

  if (client?.connected) {
    chat.setStatus("connected", session?.sessionId || "");
    return;
  }

  chat.setStatus("starting ACP…");
  client = new AcpClient();
  client.on("stderr", (chunk: string) => {
    const t = chunk.trim();
    if (t) {
      console.log("[agent-ide acp]", t);
    }
  });
  client.on("exit", () => {
    chat.setStatus("disconnected");
    chat.push({ role: "system", text: "ACP process exited" });
    session = null;
    client = null;
  });

  await client.start(cfg.opencodePath, cfg.cwd);
  session = new AcpSession(client);
  wireSession(chat, session);

  const id = await session.create(cfg.cwd, cfg.defaultModel, cfg.defaultMode);
  chat.setStatus("connected", id);
  chat.push({
    role: "system",
    text: `Connected · model ${cfg.defaultModel} · cwd ${cfg.cwd}`,
  });
}

async function disconnect(chat: ChatViewProvider): Promise<void> {
  if (client) {
    await client.stop();
  }
  client = null;
  session = null;
  chat.setStatus("disconnected");
  chat.push({ role: "system", text: "Disconnected" });
}

async function newSession(chat: ChatViewProvider): Promise<void> {
  const cfg = getConfig();
  if (!client?.connected) {
    await connect(chat);
    return;
  }
  if (!session) {
    session = new AcpSession(client);
    wireSession(chat, session);
  }
  chat.clear();
  const id = await session.create(cfg.cwd, cfg.defaultModel, cfg.defaultMode);
  chat.setStatus("connected", id);
  chat.push({ role: "system", text: `New session · ${id}` });
}

async function sendPrompt(chat: ChatViewProvider, text: string): Promise<void> {
  if (!session?.sessionId) {
    await connect(chat);
  }
  if (!session) {
    throw new Error("No session");
  }
  chat.push({ role: "user", text });
  chat.setStatus("thinking…", session.sessionId || "");
  try {
    await session.prompt(text);
    chat.setStatus("connected", session.sessionId || "");
  } catch (err) {
    chat.setStatus("connected", session.sessionId || "");
    throw err;
  }
}

function wireSession(chat: ChatViewProvider, s: AcpSession): void {
  s.removeAllListeners("chunk");
  s.on("chunk", (chunk) => {
    if (chunk.kind === "agent") {
      chat.appendAgent(chunk.text);
    }
  });
}
