from pathlib import Path

# shell API /api/models
sp = Path("agent/shell_server.py")
st = sp.read_text(encoding="utf-8")
if '/api/models"' not in st and "/api/models'" not in st and '@app.get("/api/models")' not in st:
    route = '''
@app.get("/api/models")
def api_models() -> dict[str, Any]:
    """Selectable free-proxy models from config.yaml (+ display names)."""
    cfg = load_config()
    models = cfg.get("models") or {}
    out = []
    for mid, meta in models.items():
        if not isinstance(meta, dict):
            continue
        if mid == "private":
            continue
        out.append(
            {
                "id": mid,
                "name": str(meta.get("upstream_model") or mid),
                "route_class": meta.get("route_class"),
                "upstream": meta.get("upstream"),
                "upstream_model": meta.get("upstream_model"),
                "pinned": not bool(meta.get("fallback")),
            }
        )
    # stable order: gemini pins first, then routes
    def key(m):
        mid = m["id"]
        if mid.startswith("gemini"):
            return (0, mid)
        return (1, mid)
    out.sort(key=key)
    agents = [
        {"id": "manager", "name": "Manager"},
        {"id": "coder", "name": "Coder"},
        {"id": "marketer", "name": "Marketer"},
    ]
    return {"models": out, "agents": agents}


'''
    st = st.replace('@app.get("/api/files")\n', route + '@app.get("/api/files")\n', 1)
    sp.write_text(st, encoding="utf-8")
    print("api/models added")
else:
    print("api/models exists")

# api.ts helpers
ap = Path("web/src/api.ts")
at = ap.read_text(encoding="utf-8")
if "export async function getModels" not in at:
    at = at.rstrip() + '''

export type ModelInfo = {
  id: string;
  name: string;
  upstream_model?: string;
  pinned?: boolean;
};

export async function getModels() {
  const r = await fetch(`${base}/api/models`);
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<{ models: ModelInfo[]; agents: { id: string; name: string }[] }>;
}
'''
    ap.write_text(at + "\n", encoding="utf-8")
    print("api getModels")
else:
    print("getModels exists")
