import json, urllib.request
req = urllib.request.Request(
    "http://127.0.0.1:4096/session",
    data=json.dumps({"title": "shell-delete-probe"}).encode(),
    headers={"Content-Type": "application/json"},
    method="POST",
)
sid = json.loads(urllib.request.urlopen(req, timeout=30).read().decode())["id"]
print("created", sid)
d = urllib.request.Request("http://127.0.0.1:4096/session/" + sid, method="DELETE")
resp = urllib.request.urlopen(d, timeout=30)
print("delete", resp.status, resp.read()[:200])
