import json, urllib.request
from pathlib import Path
from agent.goals import goal_create, goal_delete, goal_dir

# 1) create + delete throwaway OpenCode session via shell API
req = urllib.request.Request(
    "http://127.0.0.1:4096/session",
    data=json.dumps({"title": "ui-delete-proof-chat"}).encode(),
    headers={"Content-Type": "application/json"},
    method="POST",
)
sid = json.loads(urllib.request.urlopen(req, timeout=30).read().decode())["id"]
print("session", sid)
dreq = urllib.request.Request(
    f"http://127.0.0.1:8788/api/sessions/{sid}",
    method="DELETE",
)
dresp = urllib.request.urlopen(dreq, timeout=30)
print("session delete", dresp.status, dresp.read().decode()[:200])

# 2) create + delete throwaway goal via shell API
g = goal_create("ui-delete-proof-goal", "OTHER")
gid = g["id"] if isinstance(g, dict) else None
if not gid:
    # goal_create may return state dict
    gid = (g or {}).get("id")
print("goal", gid, "exists", (Path.home()/"agent-data"/"goals"/gid).is_dir())
greq = urllib.request.Request(
    f"http://127.0.0.1:8788/api/goals/{gid}",
    method="DELETE",
)
gresp = urllib.request.urlopen(greq, timeout=30)
print("goal delete", gresp.status, gresp.read().decode()[:200])
print("goal gone", not (Path.home()/"agent-data"/"goals"/gid).exists())
