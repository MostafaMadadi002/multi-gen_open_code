"""Streamlit control panel for the multi-agent worker."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from worker.config import (  # noqa: E402
    collect_gemini_keys,
    load_environment,
    load_yaml_config,
    openrouter_api_key,
    role_roster,
    workspace_path,
)
from worker.runner import list_run_files, run_worker  # noqa: E402

st.set_page_config(
    page_title="Multi-Agent Worker",
    page_icon="⚙️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600&family=IBM+Plex+Mono:wght@400;500&display=swap');
      html, body, [class*="css"]  {
        font-family: 'IBM Plex Sans', sans-serif;
      }
      .stApp {
        background:
          radial-gradient(1200px 600px at 10% -10%, #1a3a4a22, transparent),
          linear-gradient(180deg, #0f1418 0%, #151b21 40%, #10151a 100%);
        color: #e8eef2;
      }
      h1, h2, h3 { letter-spacing: -0.02em; }
      .block-container { padding-top: 1.4rem; }
      div[data-testid="stSidebar"] {
        background: #0c1115;
        border-right: 1px solid #243039;
      }
      .timeline-card {
        border: 1px solid #2a3a44;
        background: #12181e;
        padding: 0.85rem 1rem;
        margin-bottom: 0.6rem;
        border-radius: 6px;
      }
      .timeline-card strong { color: #9fd3c7; }
      .mono { font-family: 'IBM Plex Mono', monospace; font-size: 0.85rem; }
      .muted { color: #8aa0ad; }
    </style>
    """,
    unsafe_allow_html=True,
)


def _init_state() -> None:
    st.session_state.setdefault("timeline", [])
    st.session_state.setdefault("last_result", None)
    st.session_state.setdefault("running", False)


def _mask(key: str) -> str:
    if len(key) <= 10:
        return "***"
    return f"{key[:6]}…{key[-4:]}"


def sidebar_status() -> None:
    load_environment()
    keys = collect_gemini_keys()
    cfg = load_yaml_config()
    st.sidebar.markdown("## Worker")
    st.sidebar.caption("CrewAI · Gemini · OpenRouter")
    st.sidebar.markdown(f"**Gemini keys:** {len(keys)}")
    for i, key in enumerate(keys, start=1):
        st.sidebar.code(f"#{i} {_mask(key)}", language=None)
    or_key = openrouter_api_key()
    st.sidebar.markdown(
        f"**OpenRouter:** {'ready · ' + _mask(or_key) if or_key else 'not set'}"
    )
    st.sidebar.divider()
    st.sidebar.markdown("### Model tiers")
    tiers = cfg.get("tiers", {})
    for name, model in tiers.items():
        st.sidebar.markdown(f"- `{name}` → `{model}`")
    st.sidebar.divider()
    st.sidebar.markdown("### Roles")
    for row in role_roster():
        st.sidebar.markdown(
            f"**{row['role']}** · `{row['tier']}`\n\n`{row['model']}`"
        )


def render_timeline(events: list[dict]) -> None:
    if not events:
        st.info("هنوز ایونتی ثبت نشده.")
        return
    for ev in events:
        kind = ev.get("kind", "")
        agent = ev.get("agent") or "—"
        model = ev.get("model") or ""
        detail = ev.get("detail") or ""
        at = ev.get("at", "")
        st.markdown(
            f"""
            <div class="timeline-card">
              <div class="mono muted">{at}</div>
              <div><strong>{kind}</strong> · {agent}</div>
              <div class="mono muted">{model}</div>
              <div>{detail}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        output = ev.get("output") or ""
        if output and kind in ("task_done", "done", "error", "step"):
            with st.expander(f"خروجی · {kind} · {agent}", expanded=(kind == "task_done")):
                st.markdown(output if len(output) < 8000 else output[:8000] + "\n…")


def main() -> None:
    _init_state()
    sidebar_status()

    st.title("Multi-Agent Worker")
    st.caption("ببین هر Agent با کدام مدل چه کاری کرده — خروجی‌ها در workspace ذخیره می‌شوند.")

    col_a, col_b = st.columns([2, 1])
    with col_a:
        prompt = st.text_area(
            "دستور کار",
            height=140,
            placeholder="مثلاً: یک لندینگ پورتفولیو بساز / پیشنهاد Upwork برای جاب React بنویس",
        )
    with col_b:
        mode = st.selectbox(
            "حالت",
            ["auto", "coding", "research", "freelance"],
            index=0,
        )
        st.markdown("**تخصیص مدل**")
        st.markdown(
            "- کدنویسی حیاتی → **strong** (`3.8-flash`)\n"
            "- برنامه‌ریزی / تحقیق → **mid** (`3.6-flash`)\n"
            "- بازاریابی / ریویو ساده → **light** (`3.5-flash-lite`)"
        )

    run_btn = st.button("▶ اجرای تیم", type="primary", use_container_width=False)

    if run_btn:
        if not prompt.strip():
            st.warning("اول یک دستور بنویس.")
        else:
            st.session_state.timeline = []
            status = st.status("در حال اجرای crew…", expanded=True)
            live_box = st.empty()

            def on_event(event) -> None:
                payload = event.__dict__ if hasattr(event, "__dict__") else dict(event)
                st.session_state.timeline.append(payload)
                with live_box.container():
                    last = st.session_state.timeline[-3:]
                    for item in last:
                        status.write(
                            f"`{item.get('kind')}` · {item.get('agent') or '—'} · "
                            f"{item.get('model') or ''}"
                        )

            with st.spinner("Agents در حال کار…"):
                result = run_worker(prompt.strip(), mode, on_event=on_event)
            st.session_state.last_result = result
            if result.timeline:
                st.session_state.timeline = result.timeline
            if result.ok:
                status.update(label="تمام شد", state="complete")
            else:
                status.update(label="خطا", state="error")

    result = st.session_state.get("last_result")

    tab_tl, tab_out, tab_files, tab_hist = st.tabs(
        ["تایم‌لاین", "نتیجه", "فایل‌ها", "ران‌های قبلی"]
    )

    with tab_tl:
        render_timeline(st.session_state.timeline)

    with tab_out:
        if result is None:
            st.caption("بعد از اجرا اینجا می‌آید.")
        elif not result.ok:
            st.error(result.error or "خطای ناشناخته")
        else:
            st.success(f"mode=`{result.mode}` · `{result.run_dir.name}`")
            st.markdown(result.result_text)

    with tab_files:
        if result is None:
            st.caption("فایل‌های workspace بعد از اجرا.")
        else:
            files = list_run_files(result.run_dir)
            if not files:
                st.warning("فایلی پیدا نشد.")
            for f in files:
                path = Path(f["abs"])
                with st.expander(f"{f['path']} ({f['size']} B)"):
                    try:
                        text = path.read_text(encoding="utf-8")
                        if f["path"].endswith((".md", ".txt", ".json", ".html", ".css", ".js", ".py")):
                            st.code(text, language=f["path"].split(".")[-1])
                        else:
                            st.text(text[:5000])
                    except Exception as exc:  # noqa: BLE001
                        st.write(f"خوانده نشد: {exc}")

    with tab_hist:
        root = workspace_path()
        runs = sorted(
            [p for p in root.iterdir() if p.is_dir()],
            key=lambda p: p.name,
            reverse=True,
        )[:30]
        if not runs:
            st.caption("هنوز رانی نیست.")
        for run in runs:
            meta_path = run / "meta.json"
            label = run.name
            if meta_path.exists():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    label = f"{run.name} · {meta.get('status', '?')} · {meta.get('prompt', '')[:60]}"
                except Exception:  # noqa: BLE001
                    pass
            if st.button(label, key=f"hist_{run.name}"):
                tl = run / "timeline.json"
                if tl.exists():
                    st.session_state.timeline = json.loads(tl.read_text(encoding="utf-8"))
                result_md = run / "RESULT.md"
                st.session_state.last_result = type(
                    "R",
                    (),
                    {
                        "ok": (run / "ERROR.txt").exists() is False and result_md.exists(),
                        "mode": run.name.split("_", 1)[0],
                        "run_id": run.name,
                        "run_dir": run,
                        "result_text": result_md.read_text(encoding="utf-8")
                        if result_md.exists()
                        else "",
                        "error": (run / "ERROR.txt").read_text(encoding="utf-8")
                        if (run / "ERROR.txt").exists()
                        else None,
                        "timeline": st.session_state.timeline,
                    },
                )()
                st.rerun()


if __name__ == "__main__":
    main()
