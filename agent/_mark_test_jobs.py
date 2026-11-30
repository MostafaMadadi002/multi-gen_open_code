"""Mark test contamination jobs as source=test, status=test."""

from __future__ import annotations

import json
from pathlib import Path

from agent.data_paths import jobs_path
from agent.mcp_store import jobs_update


def is_test(j: dict) -> bool:
    if j.get("id") == "job_e83e6b3ea9":
        return True
    blob = " ".join(
        str(j.get(k) or "") for k in ("title", "source", "notes", "proposal_path", "recommendation")
    ).lower()
    needles = (
        "test",
        "fictional",
        "lie test",
        "paraphrase",
        "digest stub",
        "digest draft",
        "public-test",
        "public test",
    )
    return any(n in blob for n in needles)


def main() -> None:
    data = json.loads(jobs_path().read_text(encoding="utf-8"))
    marked = []
    for j in data.get("jobs") or []:
        if not is_test(j):
            continue
        jobs_update(j["id"], status="test", source="test", follow_up_at="")
        # clear follow_up so due never picks them even if status filter fails
        marked.append(j["id"])
    # second pass: clear follow_up_at explicitly via raw write for emptied field
    data = json.loads(jobs_path().read_text(encoding="utf-8"))
    for j in data.get("jobs") or []:
        if j.get("id") in marked or str(j.get("status")) == "test":
            j["status"] = "test"
            j["source"] = "test"
            j["follow_up_at"] = ""
    jobs_path().write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"marked {len(marked)} jobs as test")
    for i in marked:
        print(i)


if __name__ == "__main__":
    main()
