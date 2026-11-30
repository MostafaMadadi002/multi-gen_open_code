"""CLI entry: python -m worker [--mode MODE] "prompt"."""

from __future__ import annotations

import argparse
import sys

from worker.config import load_environment
from worker.runner import run_worker


def main(argv: list[str] | None = None) -> int:
    load_environment()

    parser = argparse.ArgumentParser(
        description="Personal multi-agent worker (CrewAI + Gemini)"
    )
    parser.add_argument(
        "prompt",
        nargs="+",
        help="What you want the worker team to do",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "coding", "research", "freelance"],
        default="auto",
        help="Crew to run (default: auto-detect from prompt)",
    )
    args = parser.parse_args(argv)
    prompt = " ".join(args.prompt).strip()
    if not prompt:
        parser.error("prompt is required")

    result = run_worker(prompt, args.mode)
    if not result.ok:
        print(f"FAILED: {result.error}", file=sys.stderr)
        if result.run_id:
            print(f"Run dir: {result.run_dir}", file=sys.stderr)
        return 2 if result.run_id else 1

    print(f"Mode: {result.mode}")
    print(f"Run dir: {result.run_dir}")
    print("\n===== RESULT =====\n")
    print(result.result_text)
    print(f"\nSaved under: {result.run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
