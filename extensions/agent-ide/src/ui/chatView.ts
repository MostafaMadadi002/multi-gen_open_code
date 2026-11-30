import * as vscode from "vscode";

export type ChatRole = "user" | "agent" | "system";

export interface ChatMessage {
  role: ChatRole;
  text: string;
}

export class ChatViewProvider implements vscode.WebviewViewProvider {
  public static readonly viewType = "agentIde.chat";

  private view?: vscode.WebviewView;
  private messages: ChatMessage[] = [];
  private status = "disconnected";
  private sessionId = "";

  constructor(
    private readonly extensionUri: vscode.Uri,
    private readonly handlers: {
      onSend: (text: string) => Promise<void>;
      onConnect: () => Promise<void>;
      onDisconnect: () => Promise<void>;
      onNewSession: () => Promise<void>;
    }
  ) {}

  resolveWebviewView(
    webviewView: vscode.WebviewView,
    _context: vscode.WebviewViewResolveContext,
    _token: vscode.CancellationToken
  ): void {
    this.view = webviewView;
    webviewView.webview.options = {
      enableScripts: true,
      localResourceRoots: [this.extensionUri],
    };
    webviewView.webview.html = this.html();
    webviewView.webview.onDidReceiveMessage(async (msg) => {
      try {
        if (msg.type === "send" && typeof msg.text === "string") {
          await this.handlers.onSend(msg.text);
        } else if (msg.type === "connect") {
          await this.handlers.onConnect();
        } else if (msg.type === "disconnect") {
          await this.handlers.onDisconnect();
        } else if (msg.type === "newSession") {
          await this.handlers.onNewSession();
        }
      } catch (err) {
        const text = err instanceof Error ? err.message : String(err);
        this.push({ role: "system", text: `Error: ${text}` });
      }
    });
    this.postState();
  }

  setStatus(status: string, sessionId = ""): void {
    this.status = status;
    this.sessionId = sessionId;
    this.postState();
  }

  push(message: ChatMessage): void {
    this.messages.push(message);
    if (this.messages.length > 200) {
      this.messages = this.messages.slice(-200);
    }
    this.postState();
  }

  appendAgent(text: string): void {
    const last = this.messages[this.messages.length - 1];
    if (last?.role === "agent") {
      last.text += text;
    } else {
      this.messages.push({ role: "agent", text });
    }
    this.postState();
  }

  clear(): void {
    this.messages = [];
    this.postState();
  }

  private postState(): void {
    this.view?.webview.postMessage({
      type: "state",
      status: this.status,
      sessionId: this.sessionId,
      messages: this.messages,
    });
  }

  private html(): string {
    return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline';" />
  <style>
    :root {
      color-scheme: light dark;
      --bg: var(--vscode-sideBar-background);
      --fg: var(--vscode-foreground);
      --muted: var(--vscode-descriptionForeground);
      --border: var(--vscode-panel-border);
      --input: var(--vscode-input-background);
      --btn: var(--vscode-button-background);
      --btnFg: var(--vscode-button-foreground);
    }
    html, body { height: 100%; margin: 0; }
    body {
      font-family: var(--vscode-font-family);
      font-size: var(--vscode-font-size);
      color: var(--fg);
      background: var(--bg);
      display: flex;
      flex-direction: column;
    }
    header {
      padding: 8px 10px;
      border-bottom: 1px solid var(--border);
      display: flex;
      gap: 6px;
      align-items: center;
      flex-wrap: wrap;
    }
    header .meta { color: var(--muted); font-size: 11px; flex: 1; min-width: 120px; }
    button {
      background: var(--btn);
      color: var(--btnFg);
      border: none;
      padding: 4px 8px;
      cursor: pointer;
      border-radius: 2px;
    }
    button.secondary {
      background: transparent;
      color: var(--fg);
      border: 1px solid var(--border);
    }
    #log {
      flex: 1;
      overflow: auto;
      padding: 10px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .msg { white-space: pre-wrap; word-break: break-word; line-height: 1.4; }
    .msg.user { opacity: 0.95; border-left: 2px solid var(--btn); padding-left: 8px; }
    .msg.agent { border-left: 2px solid var(--muted); padding-left: 8px; }
    .msg.system { color: var(--muted); font-size: 12px; }
    .role { font-size: 10px; text-transform: uppercase; color: var(--muted); margin-bottom: 2px; }
    footer {
      border-top: 1px solid var(--border);
      padding: 8px;
      display: flex;
      gap: 6px;
    }
    textarea {
      flex: 1;
      resize: none;
      min-height: 54px;
      background: var(--input);
      color: var(--fg);
      border: 1px solid var(--border);
      padding: 6px;
      font-family: inherit;
    }
  </style>
</head>
<body>
  <header>
    <button id="connect">Connect</button>
    <button id="disconnect" class="secondary">Disconnect</button>
    <button id="newSession" class="secondary">New</button>
    <div class="meta" id="meta">disconnected</div>
  </header>
  <div id="log"></div>
  <footer>
    <textarea id="input" placeholder="Message OpenCode (local ACP)…"></textarea>
    <button id="send">Send</button>
  </footer>
  <script>
    const vscode = acquireVsCodeApi();
    const log = document.getElementById('log');
    const meta = document.getElementById('meta');
    const input = document.getElementById('input');

    document.getElementById('connect').onclick = () => vscode.postMessage({ type: 'connect' });
    document.getElementById('disconnect').onclick = () => vscode.postMessage({ type: 'disconnect' });
    document.getElementById('newSession').onclick = () => vscode.postMessage({ type: 'newSession' });
    document.getElementById('send').onclick = send;
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        send();
      }
    });

    function send() {
      const text = input.value.trim();
      if (!text) return;
      vscode.postMessage({ type: 'send', text });
      input.value = '';
    }

    window.addEventListener('message', (event) => {
      const msg = event.data;
      if (msg.type !== 'state') return;
      meta.textContent = msg.sessionId
        ? msg.status + ' · ' + msg.sessionId
        : msg.status;
      log.innerHTML = '';
      for (const m of msg.messages || []) {
        const el = document.createElement('div');
        el.className = 'msg ' + m.role;
        const role = document.createElement('div');
        role.className = 'role';
        role.textContent = m.role;
        const body = document.createElement('div');
        body.textContent = m.text;
        el.appendChild(role);
        el.appendChild(body);
        log.appendChild(el);
      }
      log.scrollTop = log.scrollHeight;
    });
  </script>
</body>
</html>`;
  }
}
