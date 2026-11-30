# OpenCode web `/proposal` (no CLI)

## English
1. `cd Desktop\multi gen` → `.\start-agent.ps1`
2. If blank page: disable VPN for localhost.
3. Open Session URL printed by start (agent-data project), e.g.  
   `http://127.0.0.1:4096/QzpcVXNlcnNcTW9zdGFmYV9NYWRhZGlcYWdlbnQtZGF0YQ/session`
4. Blocker: empty home Projects + Desktop/`multi gen` space/picker issues. Fix: OpenCode started with cwd=`%USERPROFILE%\agent-data` + that deep link (MCP still `~/.config/opencode/opencode.jsonc`).
5. Composer: type `/proposal ` + paste job → Enter. Wait for Done (agent must call `lint_file`).
6. Stop: `.\stop-agent.ps1`. CLI anywhere: `agent jobs` / `agent proposal-lint <file>`.

## goLance / email inbox (no login, no scrape)
1. Open the goLance (or other) alert email in your normal mail client.
2. Copy only the job text you care about (title, budget, description, link).
3. From `Desktop\multi gen`: `python -m agent inbox add --clipboard` (or pipe text into `python -m agent inbox add`).
4. File lands in `%USERPROFILE%\agent-data\inbox\jobs\<timestamp>.txt`.
5. List: `python -m agent inbox list`.
6. Tell the manager to scout `inbox-jobs` / run job-lint on that file — no automation logs in or scrapes platforms.
7. Manual check approve (you only): `python -m agent goal approve <goal_id> <check_id>`.
8. Agents cannot approve (bash deny + no MCP approve tool).
9. Never paste passwords or session cookies into inbox files.
10. Stop stack when done: `.\stop-agent.ps1`.

## فارسی
1. `.\start-agent.ps1` را از `Desktop\multi gen` اجرا کن.
2. صفحه خالی = VPN را برای localhost خاموش کن.
3. لینک Session که start چاپ می‌کند را باز کن (پروژه agent-data).
4. مشکل قبلی: Projects خالی / پوشه با فاصله. حل: cwd=agent-data + لینک بالا.
5. `/proposal` + متن آگهی → Enter → تا Done صبر کن.
6. توقف: `.\stop-agent.ps1` — از هر جا: `agent jobs`
