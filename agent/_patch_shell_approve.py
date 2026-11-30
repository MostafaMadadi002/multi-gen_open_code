from pathlib import Path
# shell_server approve endpoint
p = Path("agent/shell_server.py")
t = p.read_text(encoding="utf-8")
route = '''
@app.post("/api/goals/{goal_id}/approve")
async def goal_approve_api(goal_id: str, request: Request) -> dict[str, Any]:
    """User-facing approve from shell chat (contract or manual check). Not for agents."""
    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"invalid json: {exc}") from exc
    if not isinstance(body, dict):
        raise HTTPException(400, "expected object")
    kind = str(body.get("kind") or "contract").strip().lower()
    try:
        if kind in ("contract", "contract_md", "waiting_approval"):
            from agent.goals import goal_approve_contract

            st = goal_approve_contract(goal_id, via="shell-ui")
            return {"ok": True, "kind": "contract", "state": st.get("state"), "goal": st}
        if kind in ("manual", "check"):
            from agent.goals import goal_approve_manual

            check_id = str(body.get("check_id") or "").strip()
            if not check_id:
                raise HTTPException(400, "check_id required")
            confirm = str(body.get("confirm_check_id") or check_id).strip()
            st = goal_approve_manual(
                goal_id,
                check_id,
                approved=True,
                from_ui=True,
                confirm_check_id=confirm,
            )
            return {"ok": True, "kind": "manual", "check_id": check_id, "goal": st}
        raise HTTPException(400, "kind must be contract|manual")
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except Exception as e:  # noqa: BLE001
        from agent.goals import GoalGateError, FileNotFoundError as _

        msg = str(e)
        code = 400 if "REFUSED" in msg or "not found" in msg.lower() else 500
        if "not found" in msg.lower():
            code = 404
        raise HTTPException(code, msg) from e


'''
if '/api/goals/{goal_id}/approve' not in t:
    t = t.replace('@app.get("/api/files")\n', route + '@app.get("/api/files")\n', 1)
    p.write_text(t, encoding="utf-8")
    print("approve route added")
else:
    print("approve route exists")

# Fix broken import in except
t = p.read_text(encoding="utf-8")
t = t.replace(
    "from agent.goals import GoalGateError, FileNotFoundError as _\n\n        msg = str(e)",
    "msg = str(e)",
)
p.write_text(t, encoding="utf-8")

import ast
ast.parse(p.read_text(encoding="utf-8"))
print("shell syntax ok")
