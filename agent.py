"""The agent loop: for every window -> (motion gate) -> VLM with memory+telemetry -> parse -> memory -> alerts -> store."""
import json, os, re, time
from datetime import timedelta
from memory import Memory
from policy import build_system_prompt, DEFAULT_CONTEXT, DEFAULT_POLICY
from store import fmt_t
from telemetry import telemetry_at, describe, hazard_alerts
from video_io import motion_score, iter_windows

SEVERITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
COOLDOWN_S, MIN_CONF = 300, 0.4

def extract_json(text):
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        raise ValueError("no JSON object in model output")
    s = t[i:j + 1]
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return json.loads(re.sub(r",\s*([}\]])", r"\1", s))

def normalize(d):
    lst = lambda k: [x for x in (d.get(k) or []) if isinstance(x, dict)]
    return {"description": str(d.get("description", "")).strip(), "objects": lst("objects"), "events": lst("events"),
            "alerts": lst("alerts"), "summary": str(d.get("summary", "")).strip()}

def is_night(dt):
    return dt.hour >= 22 or dt.hour < 5

class DroneAgent:
    def __init__(self, vlm, store, start_dt, context=DEFAULT_CONTEXT, policy=DEFAULT_POLICY, telemetry=None,
                 gate_threshold=2.0, thumbs_dir=None):
        self.vlm, self.store, self.start_dt, self.telemetry = vlm, store, start_dt, telemetry
        self.system = build_system_prompt(context, policy)
        self.gate, self.thumbs_dir = gate_threshold, thumbs_dir
        self.memory, self._last_alert, self._prev_had_objects = Memory(), {}, False
        self.stats = {"windows": 0, "vlm_calls": 0, "skipped_by_gate": 0, "retries": 0, "alerts_dropped": 0, "latency_total": 0.0}
        if thumbs_dir:
            os.makedirs(thumbs_dir, exist_ok=True)

    # ---------- prompt ----------
    def _user_content(self, frames, clock_dt, tel):
        t0, t1 = frames[0][0], frames[-1][0]
        head = (f"{self.memory.prompt_block()}\n\nCURRENT TIME: {clock_dt:%Y-%m-%d %H:%M} ({'night' if is_night(clock_dt) else 'day'})\n"
                f"DRONE TELEMETRY: {describe(tel)}\n"
                f"The next {len(frames)} frames cover t={fmt_t(t0)} to t={fmt_t(t1)} of the video, in order.")
        content = [{"type": "text", "text": head}]
        for t, im in frames:
            content += [{"type": "text", "text": f"Frame at t={fmt_t(t)}:"}, {"type": "image", "image": im}]
        content.append({"type": "text", "text": "Analyse this window now. Return ONLY the JSON object."})
        return content

    def _ask(self, content):
        raw = self.vlm.chat(self.system, content, 900)
        try:
            return normalize(extract_json(raw))
        except Exception:
            self.stats["retries"] += 1
            fix = [{"type": "text", "text": "Convert the text below into ONE valid JSON object that follows the schema. Output only JSON.\n" + raw[:4000]}]
            try:
                return normalize(extract_json(self.vlm.chat(self.system, fix, 900)))
            except Exception:
                return {"description": raw[:300], "objects": [], "events": [], "alerts": [], "summary": ""}

    # ---------- alerts ----------
    def _emit(self, wid, t, clock, sev, cat, msg, rec, evidence, entity, conf, source):
        key = (entity or "-", cat, re.sub(r"\W+", " ", msg.lower())[:50])
        if key in self._last_alert and t - self._last_alert[key] < COOLDOWN_S:
            return
        self._last_alert[key] = t
        a = dict(window_id=wid, t=t, clock=clock, severity=sev, category=cat, message=msg, recommendation=rec,
                 evidence=evidence, entity_id=entity, confidence=conf, source=source)
        self.store.add_alert(**a)
        self.memory.remember_alert(a)

    def _handle_alerts(self, wid, t1, clock, parsed, tel):
        for a in parsed["alerts"]:
            msg, ev = str(a.get("message", "")).strip(), str(a.get("evidence", "")).strip()
            try:
                conf = float(a.get("confidence", 0.7))
            except (TypeError, ValueError):
                conf = 0.7
            if not msg or not ev or conf < MIN_CONF:
                self.stats["alerts_dropped"] += 1
                continue
            sev = str(a.get("severity", "MEDIUM")).upper()
            cat = str(a.get("category", "security")).lower()
            self._emit(wid, t1, clock, sev if sev in SEVERITIES else "MEDIUM", cat if cat in ("security", "safety") else "security",
                       msg, str(a.get("recommendation", "")), ev, a.get("entity_id"), conf, "vlm")
        for sev, msg, rec in hazard_alerts(tel):
            self._emit(wid, t1, clock, sev, "safety", msg, rec, f"telemetry: {describe(tel)}", None, 1.0, "telemetry")

    # ---------- one window ----------
    def process_window(self, wid, frames):
        t0, t1 = frames[0][0], frames[-1][0]
        clock_dt = self.start_dt + timedelta(seconds=t1)
        clock = f"{clock_dt:%Y-%m-%d %H:%M:%S}"
        tel = telemetry_at(self.telemetry, t1)
        thumb = ""
        if self.thumbs_dir:
            im = frames[len(frames) // 2][1].copy()
            im.thumbnail((480, 480))
            thumb = f"thumbs/w{wid}.jpg"
            im.save(os.path.join(os.path.dirname(self.thumbs_dir.rstrip("/")), thumb))
        self.stats["windows"] += 1
        skipped = motion_score([f for _, f in frames]) < self.gate and not self._prev_had_objects
        latency = 0.0
        if skipped:
            self.stats["skipped_by_gate"] += 1
            parsed = {"description": "No significant change in view (skipped by motion gate).", "objects": [], "events": [], "alerts": [], "summary": ""}
        else:
            s = time.time()
            parsed = self._ask(self._user_content(frames, clock_dt, tel))
            latency = time.time() - s
            self.stats["vlm_calls"] += 1
            self.stats["latency_total"] += latency
            parsed = self.memory.update(parsed, t0, t1)
        self._prev_had_objects = bool(parsed["objects"])
        for o in parsed["objects"]:
            self.store.add_sighting(window_id=wid, t=t0, entity_id=o["entity_id"], location=str(o.get("location", "")), activity=str(o.get("activity", "")))
        for e in parsed["events"]:
            self.store.add_event(window_id=wid, t=t0, type=str(e.get("type", "other")), entity_id=e.get("entity_id"), detail=str(e.get("detail", "")))
        self.store.save_entities(self.memory.entities)
        self._handle_alerts(wid, t1, clock, parsed, tel)
        text = " ".join([parsed["description"]] + [f"{o.get('type','')} {o.get('description','')} {o.get('location','')} {o.get('activity','')}" for o in parsed["objects"]]
                        + [e.get("detail", "") for e in parsed["events"]] + [a.get("message", "") for a in parsed["alerts"]])
        self.store.add_window(dict(id=wid, t_start=t0, t_end=t1, clock=clock, description=parsed["description"],
                                   objects_json=json.dumps(parsed["objects"]), summary=self.memory.summary, skipped=int(skipped),
                                   latency=latency, thumb=thumb, search_text=text))
        self.store.commit()
        return parsed

    def run(self, frames_iter, window=6, progress=print):
        for wid, frames in enumerate(iter_windows(frames_iter, window), 1):
            p = self.process_window(wid, frames)
            progress(f"[w{wid} {fmt_t(frames[0][0])}-{fmt_t(frames[-1][0])}] {p['description'][:110]}")
        return self.finish()

    def finish(self):
        from qa import video_summary
        st = dict(self.stats)
        st["avg_latency_s"] = round(st["latency_total"] / st["vlm_calls"], 2) if st["vlm_calls"] else 0.0
        self.store.set_meta("stats", st)
        self.store.set_meta("running_summary", self.memory.summary)
        self.store.set_meta("video_summary", video_summary(self.store, self.vlm, self.memory.summary))
        self.store.commit()
        return st
