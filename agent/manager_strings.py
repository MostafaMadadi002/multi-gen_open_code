"""Deterministic Persian UI strings for manager (forward verbatim)."""

from __future__ import annotations

from typing import Any


GREETING_MENU_FA = """سلام. من manager هستم.

کارهایی که انجام می‌دهم:
1) FIND JOBS — پیدا کردن gig یا پروژه مناسب
2) /target یا BUILD A DEMO — قفل هدف قابل اندازه‌گیری و کار تا رسیدن (مثل Cloud Code)
3) FEEDBACK — اعمال بازخورد روی demo فعال
4) STATUS — وضعیت goalها، board و jobها
5) OTHER — اگر نوع درخواست روشن نیست، یک خط توضیح بده

برای هدف بزرگ بنویس: /target <شرح هدف نهایی>
برای ادامه بگو کدام مورد مد نظر است."""

ERR_FA = {
    "no_goal": "هدف فعالی روی disk نیست.",
    "tool_failed": "ابزار لازم اجرا نشد. دوباره تلاش کن یا جزئیات را بفرست.",
    "quota": "ظرفیت مدل کافی نیست (WAITING_QUOTA). بعداً ادامه می‌دهیم یا limit را در terminal تنظیم کن.",
    "approve_cli": (
        "برای تأیید CONTRACT در shell روی دکمه Approve بزن "
        "(http://127.0.0.1:8788/) یا همان‌جا بنویس: approved\n"
        "برای manual check:\n"
        "python -m agent goal approve <goal_id> <check_id>"
    ),
    "unknown": "خطای داخلی. جزئیات فنی را در log ببین.",
}


def waiting_for_me_fa(items: list[str] | None) -> str:
    rows = [str(x).strip() for x in (items or []) if str(x).strip()]
    if not rows:
        return "موردی که منتظر تو باشد ثبت نشده است."
    lines = ["موارد waiting-for-me:"]
    for i, x in enumerate(rows, 1):
        lines.append(f"{i}) {x}")
    lines.append("")
    lines.append(
        "اگر نیاز به approve دستی است فقط در terminal:\n"
        "python -m agent goal approve <goal_id> <check_id>"
    )
    return "\n".join(lines)


def status_fa(payload: dict[str, Any]) -> str:
    """Build /status text from goal/board/jobs snapshots (already loaded by caller)."""
    active = payload.get("active") or {}
    if not isinstance(active, dict):
        active = {}
    board = payload.get("board") or []
    jobs = payload.get("jobs") or []
    if not isinstance(board, list):
        board = []
    if not isinstance(jobs, list):
        jobs = []

    gid = str(active.get("id") or active.get("goal_id") or "").strip() or "(none)"
    state = str(active.get("state") or "none")
    title = str(active.get("title") or "").strip() or "-"
    task = ""
    cur = active.get("current_task") or active.get("task") or {}
    if isinstance(cur, dict):
        task = str(cur.get("brief") or cur.get("title") or "").strip()
    cycles = active.get("cycles") or active.get("cycle") or ""
    waiting = active.get("waiting_for_me") or []

    project_dir = str(active.get("project_dir") or active.get("cwd") or "").strip()
    key_files = active.get("key_files") or []
    run_hint = str(active.get("run_hint") or "").strip()
    urls = active.get("urls") or []

    lines = [
        "وضعیت:",
        f"- goal: {gid}",
        f"- title: {title}",
        f"- state: {state}",
    ]
    if project_dir:
        lines.append(f"- project folder: {project_dir}")
    if isinstance(key_files, list) and key_files:
        lines.append("- key files:")
        for kf in key_files[:8]:
            if isinstance(kf, dict):
                lines.append(f"  · {kf.get('path') or kf.get('name')}")
            else:
                lines.append(f"  · {kf}")
    if isinstance(urls, list) and urls:
        lines.append("- urls:")
        for u in urls[:6]:
            lines.append(f"  · {u}")
    if run_hint:
        lines.append("- how to run:")
        lines.append(run_hint)
    if task:
        lines.append(f"- task: {task}")
    if cycles != "":
        lines.append(f"- cycles: {cycles}")
    lines.append(f"- board items: {len(board)}")
    lines.append(f"- jobs logged: {len(jobs)}")
    lines.append("")
    lines.append(waiting_for_me_fa(waiting if isinstance(waiting, list) else []))
    return "\n".join(lines)


def ready_text(kind: str, *, error_key: str = "", data: dict[str, Any] | None = None) -> dict[str, Any]:
    k = (kind or "").strip().lower()
    data = data or {}
    if k in ("greeting", "menu", "greeting_menu"):
        text = GREETING_MENU_FA
    elif k in ("status", "/status"):
        text = status_fa(data)
    elif k in ("waiting", "waiting_for_me"):
        items = data.get("waiting_for_me") or data.get("items") or []
        if not isinstance(items, list):
            items = []
        text = waiting_for_me_fa(items)
    elif k in ("error", "err"):
        text = ERR_FA.get(error_key or str(data.get("error_key") or "unknown"), ERR_FA["unknown"])
    else:
        return {
            "ok": False,
            "kind": k,
            "error": "unknown kind; use greeting|status|waiting_for_me|error",
            "text": "",
        }
    return {
        "ok": True,
        "kind": k,
        "verbatim": True,
        "instruction": "Forward the text field to the user unchanged. Do not paraphrase.",
        "text": text,
    }
