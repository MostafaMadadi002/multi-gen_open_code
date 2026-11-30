import json, urllib.request
sid = "ses_e0cef5b3cffe0Q1RM4ixxJOA11"
bodies = [
    {"parts": [{"type": "text", "text": "ping"}]},
    {"prompt": "ping"},
    {
        "parts": [{"type": "text", "text": "ping"}],
        "agent": "manager",
        "model": {"providerID": "free-proxy", "modelID": "public-manager"},
    },
]
for b in bodies:
    data = json.dumps(b).encode()
    for path in [f"/session/{sid}/prompt", f"/session/{sid}/message"]:
        try:
            req = urllib.request.Request(
                "http://127.0.0.1:4096" + path,
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            r = urllib.request.urlopen(req, timeout=15)
            print(path, list(b.keys()), "OK", r.status, r.read()[:120])
        except Exception as e:
            body = b""
            code = getattr(e, "code", None)
            if hasattr(e, "read"):
                try:
                    body = e.read()[:300]
                except Exception:
                    pass
            print(path, list(b.keys()), code, body or e)
