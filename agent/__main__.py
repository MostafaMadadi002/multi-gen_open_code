"""CLI: python -m agent doctor | status | proxy | baseline."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def cmd_doctor(args: argparse.Namespace) -> int:
    if getattr(args, "doctor_target", None) == "config":
        from agent.config_doctor import print_config_doctor, run_config_doctor

        report = run_config_doctor(
            inject_bad_webfetch_example=bool(getattr(args, "demo_bad_webfetch", False))
        )
        print_config_doctor(report)
        return 0 if report.get("ok") else 1

    from agent.doctor import DOCTOR_PATH, print_doctor_table, run_doctor

    report = run_doctor()
    print_doctor_table(report)
    print(f"Wrote {DOCTOR_PATH}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    from agent.status import print_status_since, print_status_table, proxy_is_up

    if getattr(args, "since", None):
        print_status_since(args.since)
        return 0
    print_status_table()
    # Capacity: only from configured limits or observed 429 thresholds
    try:
        from agent.budget import remaining_capacity_today

        snap = remaining_capacity_today()
        live = proxy_is_up()
        print()
        if live:
            print("=== capacity today (from configured limits or observed 429 thresholds) ===")
        else:
            print(
                "=== capacity today (PROXY DOWN — historical log only; NOT live quota) ==="
            )
        print(snap["labels"]["req"])
        print(snap["labels"]["success"])
        print(snap["labels"]["remaining_cycles"])
        print(f"threshold min_remaining_cycles={snap['min_remaining_cycles']}")
        for r in snap.get("routes") or []:
            lim = r.get("limit") or "UNKNOWN"
            rem = r.get("remaining_cycles_estimate")
            if lim == "UNKNOWN" or rem is None:
                print(
                    f"  {r['route'][:48]}: limit=UNKNOWN "
                    f"observed req_today={r.get('req_today_measured')} "
                    f"(no cycles figure)"
                )
            else:
                print(
                    f"  {r['route'][:48]}: limit={lim} rpd={r.get('limit_rpd')} "
                    f"remaining_cycles≈{rem} "
                    f"(req_today={r.get('req_today_measured')}) "
                    f"[{r.get('remaining_source')}]"
                )
        chosen = snap.get("chosen_route") or {}
        if chosen.get("remaining_cycles_estimate") is None:
            print("chosen_route=(none with known limit)")
        else:
            print(
                f"chosen_route={chosen.get('route')} "
                f"remaining≈{chosen.get('remaining_cycles_estimate')} "
                f"resume_at≈{snap.get('resume_at')}"
            )
    except Exception as exc:  # noqa: BLE001
        print(f"(capacity unavailable: {exc})")
    return 0


def cmd_limits(args: argparse.Namespace) -> int:
    from agent.limits_cli import get_limits, set_route_limits

    if args.limits_cmd == "set":
        entry = set_route_limits(args.route, rpd=args.rpd, rpm=args.rpm)
        print(json.dumps({"ok": True, "route": args.route, "limits": entry}, indent=2))
        return 0
    if args.limits_cmd == "list":
        print(json.dumps(get_limits(), indent=2, ensure_ascii=False))
        return 0
    print("usage: python -m agent limits set <route> --rpd N [--rpm N]", file=sys.stderr)
    return 2


def cmd_board(_: argparse.Namespace) -> int:
    from agent.mcp_store import board_list
    from agent.tables import print_board_table

    print_board_table(board_list())
    return 0


def cmd_jobs(args: argparse.Namespace) -> int:
    from agent.mcp_store import jobs_due, jobs_list, jobs_set_status
    from agent.tables import print_jobs_table

    if getattr(args, "due", False):
        print_jobs_table(jobs_due())
        return 0
    if getattr(args, "set_status", None):
        jid, status = args.set_status
        job = jobs_set_status(jid, status, follow_up_at=getattr(args, "follow_up", "") or "")
        print(json.dumps(job, indent=2))
        return 0
    print_jobs_table(jobs_list())
    return 0


def cmd_digest(args: argparse.Namespace) -> int:
    from agent.digest import run_digest

    result = run_digest(extra_pasted=getattr(args, "paste", "") or "")
    print(json.dumps(result, indent=2))
    print(f"\nDigest: {result['digest_path']}")
    return 0


def cmd_rank(args: argparse.Namespace) -> int:
    from agent.rank import run_rank

    pasted = getattr(args, "paste", "") or ""
    if getattr(args, "file", None):
        pasted = Path(args.file).read_text(encoding="utf-8")
    result = run_rank(pasted=pasted)
    # JSON-serializable summary without full job texts
    summary = {
        "rank_path": result["rank_path"],
        "draft_count": result["draft_count"],
        "ranked": [
            {k: v for k, v in j.items() if k != "text"} for j in result["ranked"]
        ],
        "to_draft_titles": [j["title"] for j in result["to_draft"]],
    }
    print(json.dumps(summary, indent=2))
    print(f"\nRank table: {result['rank_path']}")
    return 0


def cmd_proxy(_: argparse.Namespace) -> int:
    from agent.proxy.server import main

    main()
    return 0


def cmd_baseline(args: argparse.Namespace) -> int:
    from agent.adapters.opencode.engine import OpenCodeEngine
    from agent.settings import load_config

    cfg = load_config()
    model = args.model or cfg.get("default_model") or "free-proxy/coding"
    engine = OpenCodeEngine()
    ver = engine.version()
    print(f"opencode version: {ver}")

    with tempfile.TemporaryDirectory(prefix="oc-baseline-") as tmp:
        tmp_path = Path(tmp)
        prompt = (
            "Create a Python script that reads a CSV and prints totals, "
            "with a pytest test, and make the tests pass. "
            "Write files in the current directory. Keep it minimal."
        )
        (tmp_path / "sample.csv").write_text(
            "item,amount\na,10\nb,25\nc,5\n", encoding="utf-8"
        )
        print(f"workdir: {tmp_path}")
        print(f"model: {model}")
        code, stdout, stderr, events = engine.run_once(
            prompt, directory=tmp_path, model=model, auto=True
        )
        events_path = ROOT / ".agent" / "baseline_events.jsonl"
        events_path.parent.mkdir(parents=True, exist_ok=True)
        with events_path.open("w", encoding="utf-8") as fh:
            for ev in events:
                fh.write(json.dumps({"type": ev.type, "data": ev.data}, ensure_ascii=False) + "\n")
        print(f"returncode={code}")
        print("--- stdout (tail) ---")
        print(stdout[-4000:])
        print("--- stderr (tail) ---")
        print(stderr[-2000:])
        print("--- files ---")
        for p in sorted(tmp_path.rglob("*")):
            if p.is_file():
                print(f"  {p.relative_to(tmp_path)} ({p.stat().st_size} B)")
        test_out = ""
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q"],
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                timeout=120,
            )
            test_out = (proc.stdout or "") + (proc.stderr or "")
            print("--- pytest ---")
            print(test_out[-3000:])
            print(f"pytest returncode={proc.returncode}")
        except Exception as exc:  # noqa: BLE001
            print(f"pytest not run: {exc}")

        summary = {
            "opencode_version": ver,
            "model": model,
            "returncode": code,
            "workdir": str(tmp_path),
            "events": len(events),
            "events_path": str(events_path),
            "pytest_tail": test_out[-1500:],
        }
        summary_path = ROOT / ".agent" / "baseline_summary.json"
        artifact_dir = ROOT / ".agent" / "baseline_files"
        artifact_dir.mkdir(parents=True, exist_ok=True)
        for p in tmp_path.rglob("*"):
            if p.is_file():
                dest = artifact_dir / p.relative_to(tmp_path)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(p.read_bytes())
        summary["artifacts"] = str(artifact_dir)
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"summary: {summary_path}")
        return 0 if code == 0 else 2


def cmd_check(args: argparse.Namespace) -> int:
    from agent.check import evaluate, fetch_messages, print_report, run_check, save_report

    if args.from_json:
        path = Path(args.from_json)
        payload = json.loads(path.read_text(encoding="utf-8"))
        sid = str(payload.get("session_id") or args.session_id or path.stem)
        messages = payload["messages"]
        report = evaluate(sid, messages)
        saved = save_report(report)
        report["saved_to"] = str(saved)
    else:
        report = run_check(args.session_id, latest=bool(args.latest))
    print_report(report)
    print(f"saved: {report.get('saved_to')}")
    v = str(report["verdict"])
    if v.startswith("VERIFIED") or v.startswith("N/A"):
        return 0
    if v == "REPORT MALFORMED":
        return 3
    return 2


def cmd_proposal_lint(args: argparse.Namespace) -> int:
    from agent.proposal_lint import lint_proposal, print_lint

    path = Path(args.file)
    if not path.is_file():
        print(f"FAIL: file not found: {path}", file=sys.stderr)
        return 2
    report = lint_proposal(path, job_text=args.job or "", kind=getattr(args, "kind", None) or "proposal")
    print_lint(report)
    return 0 if report["overall"] == "PASS" else 1


def cmd_job_lint(args: argparse.Namespace) -> int:
    from agent.job_lint import lint_job, print_job_lint

    if getattr(args, "json_file", None):
        job = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
    else:
        job = {
            "id": args.id,
            "url": args.url,
            "source_path": args.source_path,
            "title": args.title,
            "budget": args.budget,
            "date": args.date,
            "payment": args.payment,
            "text": args.text or "",
            "notes": args.notes or "",
        }
    report = lint_job(job)
    print_job_lint(report)
    return 0 if report.get("listable") else 1


def cmd_profile(args: argparse.Namespace) -> int:
    from agent.profile_apply import apply_pending, pending_diff

    if args.profile_cmd == "diff":
        print(pending_diff())
        return 0
    if args.profile_cmd == "apply":
        yes = True if args.yes else (False if args.no else None)
        msg = apply_pending(yes=yes)
        print(msg)
        return 0
    print("usage: python -m agent profile apply|diff", file=sys.stderr)
    return 2


def cmd_goal(args: argparse.Namespace) -> int:
    from agent.goals import GoalGateError, goal_approve_manual

    if args.goal_cmd == "approve":
        try:
            st = goal_approve_manual(
                args.goal_id,
                args.check_id,
                approved=not args.reject,
                from_cli=True,
                skip_interactive=False,
            )
        except (GoalGateError, FileNotFoundError, ValueError, PermissionError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        appr = (st.get("manual_approvals") or {}).get(args.check_id)
        print(
            json.dumps(
                {
                    "ok": True,
                    "goal_id": args.goal_id,
                    "check_id": args.check_id,
                    "approval": appr,
                    "approvals_log": f"agent-data/goals/{args.goal_id}/approvals.jsonl",
                },
                indent=2,
            )
        )
        return 0
    print("usage: python -m agent goal approve <goal_id> <check_id>", file=sys.stderr)
    return 2


def cmd_inbox(args: argparse.Namespace) -> int:
    from agent.inbox_cli import inbox_add, inbox_list

    if args.inbox_cmd == "add":
        try:
            path = inbox_add(from_clipboard=bool(args.clipboard))
        except (ValueError, RuntimeError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(path)
        return 0
    if args.inbox_cmd == "list":
        for p in inbox_list():
            print(f"{p.name}\t{p.stat().st_size}\t{p}")
        return 0
    print("usage: python -m agent inbox add|list", file=sys.stderr)
    return 2


def cmd_usage(_: argparse.Namespace) -> int:
    from agent.usage_report import print_usage_table

    print_usage_table()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agent")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_doc = sub.add_parser("doctor", help="2-step tool round-trip probe via proxy")
    p_doc.add_argument(
        "doctor_target",
        nargs="?",
        default=None,
        choices=("config",),
        help="config = validate OpenCode opencode.jsonc + agents/commands (no network)",
    )
    p_doc.add_argument(
        "--demo-bad-webfetch",
        action="store_true",
        help="With doctor config: also inject the historical webfetch URL-map mistake as a FAIL example",
    )
    p_doc.set_defaults(func=cmd_doctor)

    p_stat = sub.add_parser("status", help="Key health from last N real proxy calls")
    p_stat.add_argument(
        "--since",
        default=None,
        help="ISO timestamp: summarize .agent/proxy_attempts.jsonl since then",
    )
    p_stat.set_defaults(func=cmd_status)

    p_board = sub.add_parser("board", help="Print shared board tasks as a table")
    p_board.set_defaults(func=cmd_board)

    p_jobs = sub.add_parser("jobs", help="Print jobs log as a table")
    p_jobs.add_argument(
        "--due",
        action="store_true",
        help="Only jobs whose follow_up_at is today or earlier",
    )
    p_jobs.add_argument(
        "--set",
        dest="set_status",
        nargs=2,
        metavar=("JOB_ID", "STATUS"),
        help="Update status: applied|replied|won|lost|skipped|drafted",
    )
    p_jobs.add_argument(
        "--follow-up",
        default="",
        help="YYYY-MM-DD follow-up date (with --set)",
    )
    p_jobs.set_defaults(func=cmd_jobs)

    p_dig = sub.add_parser("digest", help="Fetch allowed public job APIs → outputs/digest/<date>.md")
    p_dig.add_argument("--paste", default="", help="Optional extra pasted job text")
    p_dig.set_defaults(func=cmd_digest)

    p_rank = sub.add_parser("rank", help="Rank pasted/inbox jobs → outputs/digest/<date>-rank.md")
    p_rank.add_argument("--paste", default="", help="Jobs separated by ---")
    p_rank.add_argument("--file", default=None, help="Path to file with jobs separated by ---")
    p_rank.set_defaults(func=cmd_rank)

    p_proxy = sub.add_parser("proxy", help="Run OpenAI-compatible key-rotation proxy")
    p_proxy.set_defaults(func=cmd_proxy)

    p_base = sub.add_parser("baseline", help="Run OpenCode baseline CSV/pytest task")
    p_base.add_argument("--model", default=None)
    p_base.set_defaults(func=cmd_baseline)

    p_chk = sub.add_parser(
        "check",
        help="Judge whether an OpenCode session's verified claim matches tool evidence",
    )
    p_chk.add_argument(
        "session_id",
        nargs="?",
        default=None,
        help="OpenCode session id (omit with --latest)",
    )
    p_chk.add_argument(
        "--latest",
        action="store_true",
        help="Use the most recently updated session from the OpenCode server",
    )
    p_chk.add_argument(
        "--from-json",
        default=None,
        help="Offline/fake fixture: JSON with {session_id, messages} (OpenCode message shape)",
    )
    p_chk.set_defaults(func=cmd_check)

    p_lint = sub.add_parser("proposal-lint", help="Lint a proposal/gig markdown file (L1–L9)")
    p_lint.add_argument("file", help="Path to proposal .md")
    p_lint.add_argument("--job", default="", help="Optional job text for L4 overlap")
    p_lint.add_argument(
        "--kind",
        default="proposal",
        choices=("proposal", "gig"),
        help="proposal=L1–L9; gig=L1,L2,L5,L6,L7,L8 only",
    )
    p_lint.set_defaults(func=cmd_proposal_lint)

    p_jl = sub.add_parser("job-lint", help="Strict lint for a scouted job + source file")
    p_jl.add_argument("--json-file", default=None, help="Path to job JSON object")
    p_jl.add_argument("--id", default="")
    p_jl.add_argument("--url", default="")
    p_jl.add_argument("--source-path", default="")
    p_jl.add_argument("--title", default="")
    p_jl.add_argument("--budget", default="")
    p_jl.add_argument("--date", default="")
    p_jl.add_argument("--payment", default="")
    p_jl.add_argument("--text", default="")
    p_jl.add_argument("--notes", default="")
    p_jl.set_defaults(func=cmd_job_lint)

    p_prof = sub.add_parser("profile", help="Profile pending apply/diff")
    p_prof_sub = p_prof.add_subparsers(dest="profile_cmd", required=True)
    p_apply = p_prof_sub.add_parser("apply", help="Show diff and apply profile.pending.md")
    p_apply.add_argument("-y", "--yes", action="store_true", help="Apply without prompt")
    p_apply.add_argument("-n", "--no", action="store_true", help="Show diff only / abort")
    p_apply.set_defaults(func=cmd_profile)
    p_diff = p_prof_sub.add_parser("diff", help="Show pending vs profile.md")
    p_diff.set_defaults(func=cmd_profile)

    p_goal = sub.add_parser("goal", help="User-only goal actions (not MCP)")
    p_goal_sub = p_goal.add_subparsers(dest="goal_cmd", required=True)
    p_gap = p_goal_sub.add_parser("approve", help="Approve a manual check (Mostafa only)")
    p_gap.add_argument("goal_id")
    p_gap.add_argument("check_id")
    p_gap.add_argument("--reject", action="store_true", help="Mark rejected instead")
    p_gap.set_defaults(func=cmd_goal)

    p_inbox = sub.add_parser("inbox", help="Paste job alerts into agent-data/inbox/jobs")
    p_inbox_sub = p_inbox.add_subparsers(dest="inbox_cmd", required=True)
    p_ia = p_inbox_sub.add_parser("add", help="Save stdin or clipboard text as inbox job file")
    p_ia.add_argument("--clipboard", action="store_true", help="Force read Windows clipboard")
    p_ia.set_defaults(func=cmd_inbox)
    p_il = p_inbox_sub.add_parser("list", help="List inbox job files")
    p_il.set_defaults(func=cmd_inbox)

    p_usage = sub.add_parser("usage", help="Reality table from proxy_attempts.jsonl")
    p_usage.set_defaults(func=cmd_usage)

    p_lim = sub.add_parser("limits", help="Set/list provider route limits (rpd/rpm) in config.yaml")
    p_lim_sub = p_lim.add_subparsers(dest="limits_cmd", required=True)
    p_lim_set = p_lim_sub.add_parser("set", help="Set --rpd/--rpm for a route key")
    p_lim_set.add_argument("route", help="Route id, e.g. gemini/gemini-3.5-flash-lite|gemini#1")
    p_lim_set.add_argument("--rpd", type=int, default=None, help="Requests per day")
    p_lim_set.add_argument("--rpm", type=int, default=None, help="Requests per minute")
    p_lim_set.set_defaults(func=cmd_limits)
    p_lim_list = p_lim_sub.add_parser("list", help="Show configured limits")
    p_lim_list.set_defaults(func=cmd_limits)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
