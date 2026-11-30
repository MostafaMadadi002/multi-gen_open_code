from pathlib import Path
p = Path("agent/goals.py")
t = p.read_text(encoding="utf-8")
if "def goal_delete(" in t:
    print("already")
else:
    insert = """
def goal_delete(goal_id: str) -> dict[str, Any]:
    \"\"\"Permanently remove a goal directory under agent-data/goals/<id>/.\"\"\"
    import shutil

    gid = (goal_id or \"\").strip()
    if not gid or gid in (\".\", \"..\", \"briefs\"):
        raise ValueError(\"invalid goal_id\")
    if \"/\" in gid or \"\\\\\" in gid or \"..\" in gid:
        raise ValueError(\"invalid goal_id\")
    root = goals_root().resolve()
    d = (root / gid).resolve()
    if d.parent != root:
        raise ValueError(\"goal_id escapes goals root\")
    if not d.is_dir() or not (d / \"state.json\").is_file():
        raise FileNotFoundError(f\"goal not found: {gid}\")
    shutil.rmtree(d)
    return {\"ok\": True, \"deleted\": gid, \"path\": str(d)}


"""
    t = t.replace("def goal_set_state(\n", insert + "def goal_set_state(\n", 1)
    p.write_text(t, encoding="utf-8")
    print("added")
