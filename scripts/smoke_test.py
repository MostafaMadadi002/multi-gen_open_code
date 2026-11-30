"""Offline + optional live smoke checks for the worker."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def test_router() -> None:
    from worker.router import detect_mode

    assert detect_mode("build a landing page") == "coding"
    assert detect_mode("compare CrewAI vs LangGraph", "auto") == "research"
    assert detect_mode("Write an Upwork proposal for React") == "freelance"
    assert detect_mode("anything", "freelance") == "freelance"
    print("OK router")


def test_key_pool() -> None:
    os.environ["GEMINI_API_KEY_1"] = "key-one"
    os.environ["GEMINI_API_KEY_2"] = "key-two"
    os.environ["GEMINI_API_KEY_3"] = "key-three"
    from worker.config import collect_gemini_keys
    from worker.llm_pool import GeminiKeyPool

    keys = collect_gemini_keys()
    assert keys[:3] == ["key-one", "key-two", "key-three"]
    pool = GeminiKeyPool(keys)
    assert pool.key_for_slot(0) == "key-one"
    assert pool.key_for_slot(1) == "key-two"
    assert pool.next_key() in keys
    print("OK key pool")


def test_file_tools() -> None:
    from worker.tools.file_tools import make_file_tools

    with tempfile.TemporaryDirectory() as tmp:
        tools = make_file_tools(Path(tmp))
        write_tool = next(t for t in tools if t.name == "write_workspace_file")
        read_tool = next(t for t in tools if t.name == "read_workspace_file")
        list_tool = next(t for t in tools if t.name == "list_workspace_files")
        write_tool.run(relative_path="hello.txt", content="hi")
        assert "hello.txt" in list_tool.run()
        assert read_tool.run(relative_path="hello.txt") == "hi"
    print("OK file tools")


def test_crew_build() -> None:
    from worker.crews import (
        build_coding_crew,
        build_freelance_crew,
        build_research_crew,
    )
    from worker.llm_pool import GeminiKeyPool

    pool = GeminiKeyPool(["fake-key-a", "fake-key-b", "fake-key-c"])
    with tempfile.TemporaryDirectory() as tmp:
        run_dir = Path(tmp)
        coding = build_coding_crew("demo", run_dir, pool=pool)
        research = build_research_crew("demo", run_dir, pool=pool)
        freelance = build_freelance_crew("demo", run_dir, pool=pool)
        assert len(coding.agents) == 3
        assert len(research.agents) == 3
        assert len(freelance.agents) == 3
    print("OK crew builders")


def maybe_live() -> None:
    from worker.config import collect_gemini_keys, load_environment

    load_environment()
    keys = collect_gemini_keys()
    # Ignore placeholder keys set by offline tests
    real = [k for k in keys if not k.startswith("key-") and k != "fake-key-a"]
    if not real:
        # re-load only from .env file values
        from dotenv import dotenv_values
        from worker.config import ENV_PATH

        values = dotenv_values(ENV_PATH)
        real = [
            v.strip()
            for k, v in values.items()
            if k and k.startswith("GEMINI_API_KEY") and v and v.strip()
        ]
    if not real:
        print("SKIP live kickoff (no real Gemini keys in .env)")
        return

    from worker.__main__ import main

    print("Running live freelance smoke...")
    code = main(
        [
            "--mode",
            "freelance",
            "Write a short Upwork proposal for a simple portfolio website job. Keep under 120 words.",
        ]
    )
    if code != 0:
        raise SystemExit(code)
    print("OK live freelance")

    print("Running live coding smoke...")
    code = main(
        [
            "--mode",
            "coding",
            "Create a single index.html with Hello Worker title and one CSS color. Tiny only.",
        ]
    )
    if code != 0:
        raise SystemExit(code)
    print("OK live coding")


def main() -> None:
    test_router()
    test_key_pool()
    test_file_tools()
    test_crew_build()
    maybe_live()
    print("All smoke checks finished.")


if __name__ == "__main__":
    main()
