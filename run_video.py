"""Run the agent on ANY video or frame folder."""
import argparse, os
from datetime import datetime
from agent import DroneAgent
from policy import DEFAULT_CONTEXT, DEFAULT_POLICY
from store import Store
from telemetry import load_telemetry
from video_io import sample_frames

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True, help="video file or folder of frames")
    ap.add_argument("--out", default="results")
    ap.add_argument("--start", default="2026-01-01 12:00", help="wall-clock time of the first frame, e.g. '2026-12-12 00:00'")
    ap.add_argument("--every", type=float, default=2.0, help="sample one frame every N seconds")
    ap.add_argument("--window", type=int, default=6, help="frames per VLM call")
    ap.add_argument("--context", default=DEFAULT_CONTEXT)
    ap.add_argument("--policy", default=None, help="text file overriding the alert policy")
    ap.add_argument("--telemetry", default=None, help="DJI .srt or CSV with real telemetry")
    ap.add_argument("--model", default="qwen/qwen3-vl-8b-instruct")
    ap.add_argument("--load4bit", action="store_true", help="ignored in API mode, kept for CLI compatibility")
    ap.add_argument("--gate", type=float, default=2.0, help="motion-gate threshold (0 disables skipping)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    from vlm import QwenVLM
    vlm = QwenVLM(a.model, load4bit=a.load4bit)
    db = os.path.join(a.out, "results.db")
    if os.path.exists(db):
        os.remove(db)
    store = Store(db)
    store.set_meta("config", {"model": a.model, "video": os.path.basename(a.video.rstrip("/")), "every_s": a.every, "window": a.window, "start": a.start})
    policy = open(a.policy).read() if a.policy else DEFAULT_POLICY
    tel = load_telemetry(a.telemetry) if a.telemetry else None
    agent = DroneAgent(vlm, store, datetime.fromisoformat(a.start), a.context, policy, tel, a.gate, os.path.join(a.out, "thumbs"))
    stats = agent.run(sample_frames(a.video, a.every), a.window)
    print("\nDONE", stats, "\nSUMMARY:", store.get_meta("video_summary"))

if __name__ == "__main__":
    main()
