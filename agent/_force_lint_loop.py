"""Continue each proposal session: force lint_file loop until PASS (max 3)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

OC = Path(r"C:\Users\Mostafa_Madadi\AppData\Roaming\npm\opencode.cmd")
BASE = "http://127.0.0.1:4096"

SESSIONS = [
    (
        "ses_e1745a0a7ffeyvR4TViZIxWDiK",
        r"C:\Users\Mostafa_Madadi\agent-data\outputs\proposals\20261117-telegram-bot-support.md",
    ),
    (
        "ses_e174367bbffe3CSmCF6MwvKA4a",
        r"C:\Users\Mostafa_Madadi\agent-data\outputs\proposals\20261117-labelled-test.md",
    ),
    (
        "ses_e1742d074ffen8lczG5Kp1tTyS",
        r"C:\Users\Mostafa_Madadi\agent-data\outputs\proposals\20261117-django-react-admin-dashboard.md",
    ),
]

MSG = """You skipped the mandatory lint loop. Do it now on this file only:

{path}

Rules reminder: open with a concrete approach to THEIR problem (not a requirements restatement); no meta "I will not claim"; no em dashes; no production/enterprise/scalable/senior/expert; no named Rahbin/client projects; kinds of work only; one idea per sentence; 90-160 words.

Steps:
1. Call agent-data_lint_file kind=proposal on that path.
2. If FAIL, edit the Proposal section and overwrite the file.
3. Call agent-data_lint_file again. Max 3 rounds total from now.
4. If still FAIL after 3, rename/save as draft-failed with lint output and jobs_update status draft-failed.
5. Report rounds and final lint lines. Do not ask me to run lint.
"""


def main() -> None:
    for sid, path in SESSIONS:
        print("continue", sid, flush=True)
        cmd = [
            str(OC),
            "run",
            "--attach",
            BASE,
            "--session",
            sid,
            "--agent",
            "freelancer",
            "--model",
            "free-proxy/public-light",
            "--format",
            "json",
            "--auto",
            MSG.format(path=path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        print("rc", proc.returncode, flush=True)
        # lint after
        lint = subprocess.run(
            ["python", "-m", "agent", "proposal-lint", path, "--kind", "proposal"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        print(lint.stdout)
        Path(path + ".lint.txt").write_text(lint.stdout or "", encoding="utf-8")


if __name__ == "__main__":
    main()
