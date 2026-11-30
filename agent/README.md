# Personal agent layer (OpenCode engine)

Custom console/UI is parked at `../agent-old-console/`. Use **OpenCode's own UI** only.

## Setup (Windows)

```powershell
cd "c:\Users\Mostafa_Madadi\Desktop\multi gen"
# keys live in repo-root .env (GEMINI_API_KEY_1..N, OPENROUTER_API_KEY)
python -m venv .venv-agent
.\.venv-agent\Scripts\Activate.ps1
pip install -r agent\requirements.txt
npm install -g opencode-ai@1.19.5
opencode --version
```

## Run

Terminal A — proxy (`127.0.0.1` only):

```powershell
.\.venv-agent\Scripts\Activate.ps1
python -m agent proxy
```

Terminal B — doctor (2-step tool round-trip) + status:

```powershell
python -m agent doctor
# writes agent/.agent/doctor.json  — "works" only if 2-step tool loop passes

python -m agent status
# Healthy / Degraded / Cooling down / Invalid key / Tool-call errors
```

## OpenCode UI (1.19.5) — use these, not a custom console

Requires proxy running and `opencode.json` in the project root (already points at `http://127.0.0.1:8787/v1`).

```powershell
cd "c:\Users\Mostafa_Madadi\Desktop\multi gen"

# TUI (default):
opencode .

# Web UI (best for screenshots / RTL check):
opencode web --port 4096 .
# opens browser to http://127.0.0.1:4096

# Headless server (Desktop app can attach):
opencode serve --port 4096
```

Desktop app is a **separate install** from https://opencode.ai/desktop (not bundled in npm 1.19.5). Point it at `http://127.0.0.1:4096` after `opencode serve`.

Non-interactive task:

```powershell
opencode run --auto --model free-proxy/coding "your prompt" --dir "c:\Users\Mostafa_Madadi\Desktop\multi gen"
```

## Layout

- `adapters/opencode/` — thin OpenCode CLI wrapper only
- `proxy/` — key rotation + thought_signature reinjection
- `config.yaml` — models / fallback (no hardcoded model ids in code)
- `.agent/` — doctor / status / proxy diagnostics

Parked: `../agent-old/` (CrewAI), `../agent-old-console/` (custom UI)
