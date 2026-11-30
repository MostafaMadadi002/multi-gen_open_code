# Patch config.yaml — add pinned Gemini models (no fallback; direct pin)
from pathlib import Path
p = Path("agent/config.yaml")
t = p.read_text(encoding="utf-8")
block = '''
  # Pinned Gemini models (selectable one-by-one in OpenCode; no chain).
  gemini-3.8-flash:
    id: gemini-3.8-flash
    route_class: public
    allow_unreviewed_fallbacks: false
    requires_tools: true
    upstream: gemini
    upstream_model: gemini-3.8-flash
    fallback: []

  gemini-3.6-flash:
    id: gemini-3.6-flash
    route_class: public
    allow_unreviewed_fallbacks: false
    requires_tools: true
    upstream: gemini
    upstream_model: gemini-3.6-flash
    fallback: []

  gemini-3.5-flash:
    id: gemini-3.5-flash
    route_class: public
    allow_unreviewed_fallbacks: false
    requires_tools: true
    upstream: gemini
    upstream_model: gemini-3.5-flash
    fallback: []

  gemini-3.5-flash-lite:
    id: gemini-3.5-flash-lite
    route_class: public
    allow_unreviewed_fallbacks: false
    requires_tools: true
    upstream: gemini
    upstream_model: gemini-3.5-flash-lite
    fallback: []

  gemini-3.1-pro-preview:
    id: gemini-3.1-pro-preview
    route_class: public
    allow_unreviewed_fallbacks: false
    requires_tools: true
    upstream: gemini
    upstream_model: gemini-3.1-pro-preview
    fallback: []

  gemini-3.1-flash-lite:
    id: gemini-3.1-flash-lite
    route_class: public
    allow_unreviewed_fallbacks: false
    requires_tools: true
    upstream: gemini
    upstream_model: gemini-3.1-flash-lite
    fallback: []

  gemini-3-flash-preview:
    id: gemini-3-flash-preview
    route_class: public
    allow_unreviewed_fallbacks: false
    requires_tools: true
    upstream: gemini
    upstream_model: gemini-3-flash-preview
    fallback: []

'''
if "gemini-3.8-flash:" not in t:
    t = t.replace("\n  private:\n", "\n" + block + "  private:\n", 1)
    # doctor models list
    if "gemini-3.6-flash" not in t.split("doctor:")[1][:800]:
        t = t.replace(
            "  models:\n    - public-light\n    - public-manager\n    - public-coding\n    - coding\n    - mid\n    - light\n",
            "  models:\n    - public-light\n    - public-manager\n    - public-coding\n    - coding\n    - mid\n    - light\n"
            "    - gemini-3.8-flash\n    - gemini-3.6-flash\n    - gemini-3.5-flash\n    - gemini-3.5-flash-lite\n"
            "    - gemini-3.1-pro-preview\n    - gemini-3.1-flash-lite\n    - gemini-3-flash-preview\n",
            1,
        )
    p.write_text(t, encoding="utf-8")
    print("config.yaml pinned gemini models added")
else:
    print("config already has pinned gemini")

# opencode.jsonc models
oc = Path(r"C:\Users\Mostafa_Madadi\.config\opencode\opencode.jsonc")
ot = oc.read_text(encoding="utf-8")
models_add = '''
        "gemini-3.8-flash": { "name": "Gemini 3.8 Flash" },
        "gemini-3.6-flash": { "name": "Gemini 3.6 Flash" },
        "gemini-3.5-flash": { "name": "Gemini 3.5 Flash" },
        "gemini-3.5-flash-lite": { "name": "Gemini 3.5 Flash-Lite" },
        "gemini-3.1-pro-preview": { "name": "Gemini 3.1 Pro (preview)" },
        "gemini-3.1-flash-lite": { "name": "Gemini 3.1 Flash-Lite" },
        "gemini-3-flash-preview": { "name": "Gemini 3 Flash (preview)" },
'''
if "gemini-3.8-flash" not in ot:
    ot = ot.replace(
        '        "private": {\n          "name": "Private (local/paid only; no public fallback)"\n        }',
        models_add + '        "private": {\n          "name": "Private (local/paid only; no public fallback)"\n        }',
        1,
    )
    oc.write_text(ot, encoding="utf-8")
    print("opencode.jsonc models added")
else:
    print("opencode.jsonc already has gemini pins")
