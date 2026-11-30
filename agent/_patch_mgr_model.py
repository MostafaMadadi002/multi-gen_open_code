from pathlib import Path
p = Path(r"C:\Users\Mostafa_Madadi\.config\opencode\agents\manager.md")
t = p.read_text(encoding="utf-8")
t = t.replace("model: free-proxy/public-light", "model: free-proxy/public-manager", 1)
p.write_text(t, encoding="utf-8")
print([ln for ln in t.splitlines() if ln.startswith("model:")][0])
