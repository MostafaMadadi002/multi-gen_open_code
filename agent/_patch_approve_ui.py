from pathlib import Path
p = Path("agent/goals.py")
t = p.read_text(encoding="utf-8")
if "def goal_approve_contract(" not in t:
    insert = '''
def goal_approve_contract(goal_id: str, *, user: str = "", via: str = "ui") -> dict[str, Any]:
    """User-facing contract approve: WAITING_APPROVAL -> RUNNING."""
    import getpass

    st = _load(goal_id)
    if st.get("state") != "WAITING_APPROVAL":
        raise GoalGateError(
            f"REFUSED: goal state is {st.get('state')!r}; contract approve only in WAITING_APPROVAL"
        )
    who = (user or "").strip() or getpass.getuser()
    append_approval_log(
        goal_id,
        check_id="CONTRACT",
        approved=True,
        user=who,
    )
    # stamp contract approval
    approvals = dict(st.get("manual_approvals") or {})
    approvals["CONTRACT"] = {
        "approved": True,
        "at": _now(),
        "via": via,
        "user": who,
    }
    st["manual_approvals"] = approvals
    _save(st)
    return goal_set_state(goal_id, "RUNNING")


'''
    t = t.replace("def goal_approve_manual(\n", insert + "def goal_approve_manual(\n", 1)
    # extend goal_approve_manual for from_ui
    old = '''def goal_approve_manual(
    goal_id: str,
    check_id: str,
    approved: bool = True,
    *,
    from_cli: bool = False,
    skip_interactive: bool = False,
    user: str = "",
) -> dict[str, Any]:
    """CLI-only path. Not exposed as MCP. Agents cannot call this successfully."""
    if not from_cli:
        raise PermissionError(
            "REFUSED: manual approve is CLI-only. "
            "Run: python -m agent goal approve <goal_id> <check_id>"
        )
    if not skip_interactive:
        confirm_check_id_interactive(check_id)
'''
    new = '''def goal_approve_manual(
    goal_id: str,
    check_id: str,
    approved: bool = True,
    *,
    from_cli: bool = False,
    from_ui: bool = False,
    skip_interactive: bool = False,
    user: str = "",
    confirm_check_id: str = "",
) -> dict[str, Any]:
    """CLI or shell-UI path. Agents/MCP cannot call this successfully."""
    if not from_cli and not from_ui:
        raise PermissionError(
            "REFUSED: manual approve is CLI/UI-only. "
            "Run: python -m agent goal approve <goal_id> <check_id> "
            "or approve in the shell chat UI."
        )
    if from_ui:
        if (confirm_check_id or "").strip() != check_id:
            raise GoalGateError(
                f"REFUSED: confirmation mismatch: typed {confirm_check_id!r}, expected {check_id!r}"
            )
    elif not skip_interactive:
        confirm_check_id_interactive(check_id)
'''
    if "from_ui: bool = False" not in t:
        if old not in t:
            raise SystemExit("approve_manual signature block missing")
        t = t.replace(old, new, 1)
        # via stamp
        t = t.replace('"via": "cli-tty"', '"via": "ui" if from_ui else "cli-tty"', 1)
    p.write_text(t, encoding="utf-8")
    print("goals.py patched")
else:
    print("goal_approve_contract exists")

import ast
ast.parse(Path("agent/goals.py").read_text(encoding="utf-8"))
print("syntax ok")
