"""Dashboard over the results produced by run_video.py (results/results.db + results/thumbs)."""
import os
import subprocess
import sys
import tempfile
import altair as alt
import pandas as pd
import streamlit as st
import qa
from store import Store, fmt_t

st.set_page_config(page_title="Drone Security Analyst (VLM)", page_icon="🛰️", layout="wide")
st.markdown("""<style>
.block-container{padding-top:1.4rem}
.sev{padding:2px 10px;border-radius:10px;font-size:.75rem;font-weight:700;color:#fff}
.CRITICAL{background:#c0152f}.HIGH{background:#e8590c}.MEDIUM{background:#d9a400}.LOW{background:#2f9e44}
.card{border:1px solid rgba(128,128,128,.25);border-left:6px solid;border-radius:8px;padding:10px 14px;margin-bottom:8px}
.card.CRITICAL{border-left-color:#c0152f}.card.HIGH{border-left-color:#e8590c}.card.MEDIUM{border-left-color:#d9a400}.card.LOW{border-left-color:#2f9e44}
</style>""", unsafe_allow_html=True)

st.sidebar.title("🛰️ Drone Security Analyst")

# --- Instant Live Video Upload & Run (No Git Push Needed) ---
st.sidebar.subheader("⚡ Analyze New Video Live")
uploaded_video = st.sidebar.file_uploader("Upload video (.mp4 / .avi / .mov)", type=["mp4", "avi", "mov"])
sim_start = st.sidebar.text_input("Patrol start time", value="2026-12-12 14:00")
gate_thresh = st.sidebar.slider("Motion gate threshold", 0.0, 3.0, 0.5, 0.1)

if uploaded_video is not None and st.sidebar.button("Run Analysis Now", type="primary", use_container_width=True):
    out_folder = "results_live"
    with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4") as tmp:
        tmp.write(uploaded_video.read())
        tmp_video_path = tmp.name

    with st.spinner("Sampling frames & running VLM analysis (~15–30s)..."):
        cmd = [
            sys.executable,
            "run_video.py",
            "--video", tmp_video_path,
            "--telemetry", "telemetry.csv",
            "--start", sim_start,
            "--every", "1.0",
            "--window", "4",
            "--gate", str(gate_thresh),
            "--out", out_folder,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)

    if os.path.exists(tmp_video_path):
        os.remove(tmp_video_path)

    if proc.returncode == 0:
        st.session_state["results_dir"] = out_folder
        st.session_state["chat"] = []
        st.sidebar.success("Live analysis complete!")
        st.rerun()
    else:
        st.sidebar.error("Video processing failed:")
        st.sidebar.code(proc.stderr[-800:])

st.sidebar.markdown("---")

# --- Results Folder Selector (Defaults to 'results', switches automatically on live run) ---
st.session_state.setdefault("results_dir", "results")
RES = st.sidebar.text_input("Results folder", key="results_dir")
DB = os.path.join(RES, "results.db")
if not os.path.exists(DB):
    st.error(f"No results found at {DB}. Upload a video in the sidebar or run `python run_video.py --video <file> --out {RES}`.")
    st.stop()

@st.cache_resource
def open_store(path, mtime):
    return Store(path)
store = open_store(DB, os.path.getmtime(DB))

vlm = None
if st.sidebar.checkbox("Use live VLM API for chat", value=bool(os.environ.get("OPENROUTER_API_KEY"))):
    @st.cache_resource
    def load_vlm(model_id):
        from vlm import QwenVLM
        return QwenVLM(model_id)
    cfg0 = store.get_meta("config", {})
    vlm = load_vlm(st.sidebar.text_input("Model", cfg0.get("model", "qwen/qwen3-vl-8b-instruct")))

cfg, stats = store.get_meta("config", {}), store.get_meta("stats", {})
windows, alerts, ents = store.get_windows(), store.get_alerts(), store.entities()
st.sidebar.caption(f"Video: {cfg.get('video','?')}  \nModel: {cfg.get('model','?')}  \nSample every {cfg.get('every_s','?')}s, {cfg.get('window','?')} frames/window")

st.title("Drone Security Analyst Agent")
st.info(store.get_meta("video_summary", "") or "No summary stored.")
c = st.columns(6)
c[0].metric("Windows", len(windows)); c[1].metric("VLM calls", stats.get("vlm_calls", 0))
c[2].metric("Skipped (motion gate)", stats.get("skipped_by_gate", 0)); c[3].metric("Entities", len(ents))
c[4].metric("Alerts", len(alerts)); c[5].metric("Avg s / VLM call", stats.get("avg_latency_s", 0))

tabs = st.tabs(["Overview", "🚨 Alerts", "🎞️ Frame descriptions", "🔎 Search index", "💬 Ask the agent", "🧩 Entities", "📈 Scale & design"])

with tabs[0]:
    if ents:
        d = pd.DataFrame(ents)
        d["label"] = d["id"] + " · " + d["type"] + " · " + d["description"].str.slice(0, 28)
        d["end"] = d["last_seen"].clip(lower=d["first_seen"] + 1)
        bars = alt.Chart(d).mark_bar(height=14).encode(
            x=alt.X("first_seen:Q", title="Video time (s)"),
            x2="end:Q",
            y=alt.Y("label:N", title=None, sort=None),
            color=alt.Color("type:N", title="Type"),
            tooltip=["id", "type", "description", "appearances", "entries"],
        )
        layers = [bars]
        if alerts:
            a = pd.DataFrame(alerts)
            layers.append(alt.Chart(a).mark_rule(strokeDash=[4, 3], color="#c0152f").encode(x="t:Q", tooltip=["clock", "severity", "message"]))
        st.altair_chart(alt.layer(*layers).properties(height=max(160, 28 * len(d))), width="stretch")
        st.caption("Bars = how long each tracked object was present. Red dashed lines = alerts.")

    if alerts:
        st.subheader("Incident Timestamps")
        st.dataframe(
            pd.DataFrame([
                {
                    "Video Time": fmt_t(a["t"]),
                    "Clock Time": a["clock"],
                    "Severity": a["severity"],
                    "Category": a["category"].upper(),
                    "Incident": a["message"],
                }
                for a in sorted(alerts, key=lambda x: x["t"])
            ]),
            width="stretch",
            hide_index=True,
        )

    st.subheader("Running summary (agent memory)")
    st.write(store.get_meta("running_summary", ""))

with tabs[1]:
    if not alerts:
        st.success("No alerts raised.")
    thumbs = {w["id"]: w["thumb"] for w in windows}
    for a in sorted(alerts, key=lambda x: x["t"]):
        l, r = st.columns([1, 4])
        th = os.path.join(RES, thumbs.get(a["window_id"], "") or "")
        if thumbs.get(a["window_id"]) and os.path.exists(th):
            l.image(th)
        r.markdown(
            f"<div class='card {a['severity']}'><span class='sev {a['severity']}'>{a['severity']}</span> "
            f"<b>[{fmt_t(a['t'])} · {a['clock']}] {a['category'].upper()}</b> · {a['message']}<br>"
            f"<small>🕒 Exact Time: <b>{a['clock']}</b> (video offset <b>{fmt_t(a['t'])}</b>) · confidence {a['confidence']:.2f} · source: {a['source']}</small><br>"
            f"<small><b>Evidence:</b> {a['evidence']}</small><br><small>➜ <b>Recommended:</b> {a['recommendation']}</small></div>",
            unsafe_allow_html=True,
        )

with tabs[2]:
    for w in windows:
        l, r = st.columns([1, 4])
        th = os.path.join(RES, w["thumb"] or "")
        if w["thumb"] and os.path.exists(th):
            l.image(th)
        r.markdown(f"**{fmt_t(w['t_start'])}–{fmt_t(w['t_end'])}** · {w['clock']}" + (" · _skipped by motion gate_" if w["skipped"] else ""))
        r.write(w["description"])

with tabs[3]:
    q = st.text_input("Search the frame index (e.g. `truck`, `person near gate`, `fence`)")
    tmax = max([w["t_end"] for w in windows] + [1])
    t1, t2 = st.slider("Time window (s)", 0, int(tmax) + 1, (0, int(tmax) + 1))
    rows = store.search_windows(q, 50) if q else store.get_windows(t1, t2)
    rows = [r for r in rows if r["t_end"] >= t1 and r["t_start"] <= t2]
    st.dataframe(
        pd.DataFrame([
            {
                "video_time": f"{fmt_t(r['t_start'])}-{fmt_t(r['t_end'])}",
                "clock_time": r["clock"],
                "description": r["description"],
            }
            for r in rows
        ]),
        width="stretch",
        hide_index=True,
    )

with tabs[4]:
    st.caption("Live model on: the VLM answers from retrieved facts with exact timestamps. Off: retrieved facts are shown directly." + (" (live model ON)" if vlm else ""))
    st.write("Try: *What time did each incident happen?* · *What objects were in the video?* · *Anything suspicious?* · *What happened between 00:10 and 00:30?*")
    st.session_state.setdefault("chat", [])
    for role, msg in st.session_state.chat:
        st.chat_message(role).markdown(msg)
    if prompt := st.chat_input("Ask about the video…"):
        timestamped_prompt = (
            f"{prompt}\n\n"
            "(Note: In your answer, explicitly state the exact video time offset MM:SS and wall-clock timestamp for every incident, alert, or sighting mentioned.)"
        )
        st.session_state.chat += [("user", prompt), ("assistant", qa.answer(store, timestamped_prompt, vlm))]
        st.rerun()

with tabs[5]:
    if ents:
        ent_df = pd.DataFrame(ents)
        if "first_seen" in ent_df.columns:
            ent_df.insert(1, "first_seen_time", ent_df["first_seen"].apply(fmt_t))
        if "last_seen" in ent_df.columns:
            ent_df.insert(2, "last_seen_time", ent_df["last_seen"].apply(fmt_t))
        st.dataframe(ent_df, width="stretch", hide_index=True)
    else:
        st.info("No tracked entities recorded.")

with tabs[6]:
    p = os.path.join(os.path.dirname(__file__), "DESIGN.md")
    st.markdown(open(p, encoding="utf-8").read() if os.path.exists(p) else "See DESIGN.md")
    st.json(stats)