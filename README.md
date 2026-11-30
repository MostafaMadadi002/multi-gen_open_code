# Multi-Agent Personal Worker (CrewAI + Gemini)

Personal multi-agent worker for coding, research, portfolio copy, and freelance proposals.

## Setup

```powershell
cd "c:\Users\Mostafa_Madadi\Desktop\multi gen"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Edit `.env` and paste your Gemini API keys (`GEMINI_API_KEY_1`, `_2`, `_3`, …).

## Usage

### Web UI (recommended)

```powershell
.\.venv\Scripts\Activate.ps1
streamlit run ui/app.py
```

Shows live timeline (who did what + which model), results, and workspace files.

### CLI

```powershell
python -m worker "Build a simple portfolio landing page in HTML/CSS"
python -m worker --mode coding "Fix the login bug and add tests outline"
python -m worker --mode research "Compare CrewAI vs LangGraph for solo builders"
python -m worker --mode freelance "Write an Upwork proposal for a React dashboard job"
```

Outputs are saved under `workspace/<run_id>/` (`timeline.json`, `RESULT.md`, …).

### Model tiers (`config.yaml`)

| Tier | Model | Used for |
|------|-------|----------|
| strong | `gemini-3.8-flash` | Developer (critical coding) |
| mid | `gemini-3.6-flash` | Manager, Researcher |
| light | `gemini-3.5-flash-lite` | Marketing, Reviewer |

OpenRouter key is stored for optional fallback models.

## Roles

| Role | Job |
|------|-----|
| Project Manager | Break down work, prioritize |
| Developer | Write / edit code |
| Researcher | Technical & market research |
| Marketing / Freelance | Proposals, bio, portfolio blurbs |
| Reviewer | Final quality pass |

## Config

- Keys: `.env`
- Models / temperatures: `config.yaml`
