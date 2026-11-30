# Decisions (M0+)

- **Engine:** Use OpenCode as the agent loop; our code is a thin layer (`adapters/opencode/` only).
- **OpenCode pin (official):** **`opencode-ai@1.19.5`** installed via official npm package `opencode-ai` (`npm install -g opencode-ai@1.19.5`, MIT license). Confirmed by `opencode --version` → `1.19.5` and `agent/.agent/OPENCODE_LICENSE.txt`.
- **Why not v2.3.0:** The official GitHub release asset `opencode-windows-x64.zip` for `v2.3.0` downloaded incomplete/corrupt (Zip "End of Central Directory" missing), so we stayed on the working official npm 1.19.5 binary instead of blocking M0/M1.
- **Old project:** There was no `agent/` folder; preserved CrewAI stack as `agent-old/worker` + `agent-old/ui` (not deleted).
- **Reuse from agent-old:** Key-collection / mask pattern inspired by old `worker/config.py` + `llm_pool.py`; re-implemented and re-tested in `agent/settings.py` + `agent/proxy/`.
- **Key rotation:** OpenCode does not rotate multiple Gemini keys → local OpenAI-compatible proxy round-robins keys, cools down on 429, falls back per `config.yaml`.
- **Model names:** Only in `agent/config.yaml` (mirrored ids in `opencode.json`).
- **Baseline model:** M0 baseline used **`free-proxy/mid`** → upstream **`gemini-3.6-flash`** (session `ses_e1d682444ffeTkNCfq9QmkeJLC`).
- **Coding tier after doctor:** `gemini-3.8-flash` tool-call probe **timed out** (`tools_snippet: {"error":"timeout: timed out"}`, http 598). Coding chain now only uses tool-passing models: `gemini-3.6-flash` then `gemini-3.5-flash-lite`.
- **MCP over plugins:** Custom tools deferred to M3 via MCP.
- **M0 Engine API:** CLI `opencode run --format json`. Custom M1 console **parked** → use OpenCode TUI/web/desktop instead.
- **Proxy bind:** Always `127.0.0.1` only; never log full API keys (last-4 mask only).
- **thought_signature (2026-11-16):** Gemini 3.x 400 on multi-turn tools when OpenCode drops `extra_content.google.thought_signature`. Fix: `proxy/signatures.py` caches signatures from responses and reinjects on the next request; also sets `thinking_budget: 0`. Doctor now requires a real 2-step tool round-trip. Status CLI: `python -m agent status`.
- **UI:** No custom console. Official options for installed 1.19.5: `opencode` TUI, `opencode web`, `opencode serve` (+ optional separate Desktop app).
