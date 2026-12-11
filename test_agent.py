import json
from datetime import datetime
import numpy as np
import pytest
from PIL import Image
from agent import DroneAgent, extract_json, normalize
from store import Store
from telemetry import load_srt, telemetry_at, hazard_alerts
import qa

class MockVLM:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []
    def chat(self, system, content, max_new_tokens=900):
        self.calls.append((system, content))
        r = self.replies.pop(0) if self.replies else "{}"
        return r if isinstance(r, str) else json.dumps(r)

def noisy(seed, n=6):
    rng = np.random.default_rng(seed)
    return [(i * 2.0, Image.fromarray(rng.integers(0, 255, (48, 48, 3), dtype=np.uint8))) for i in range(n)]

def static(n=6):
    im = Image.new("RGB", (48, 48), (90, 90, 90))
    return [(i * 2.0, im) for i in range(n)]

START = datetime(2026, 12, 12, 0, 0)
def make(replies, **kw):
    s = Store()
    return DroneAgent(MockVLM(replies), s, START, **kw), s

TRUCK = {"description": "A blue truck stops at the gate.", "summary": "Blue truck arrived at gate.",
         "objects": [{"entity_id": "N1", "type": "truck", "description": "blue pickup truck", "location": "main gate", "activity": "stopped"}],
         "events": [{"type": "entered", "entity_id": "N1", "detail": "enters through gate"}], "alerts": []}

def test_memory_links_entity_across_windows():
    ag, s = make([TRUCK, {"description": "The truck leaves.", "summary": "Truck arrived and left.",
                          "objects": [{"entity_id": "E1", "type": "truck", "description": "blue pickup truck", "location": "gate", "activity": "leaving"}],
                          "events": [{"type": "left", "entity_id": "E1", "detail": "leaves"}], "alerts": []}])
    ag.process_window(1, noisy(1)); ag.process_window(2, noisy(2))
    e = s.entities()
    assert len(e) == 1 and e[0]["id"] == "E1" and e[0]["appearances"] == 2 and e[0]["entries"] == 1

def test_alert_without_evidence_is_dropped():
    bad = {"description": "x", "objects": [], "events": [], "summary": "",
           "alerts": [{"severity": "HIGH", "category": "security", "message": "Intruder", "recommendation": "Call guard", "evidence": ""}]}
    good = {"description": "x", "objects": [], "events": [], "summary": "",
            "alerts": [{"severity": "high", "category": "security", "message": "Person loitering at gate", "recommendation": "Dispatch guard",
                        "evidence": "same person at gate in all 6 frames", "confidence": 0.9}]}
    ag, s = make([bad, good])
    ag.process_window(1, noisy(1)); ag.process_window(2, noisy(2))
    al = s.get_alerts()
    assert len(al) == 1 and al[0]["severity"] == "HIGH" and ag.stats["alerts_dropped"] == 1

def test_motion_gate_and_index_search():
    ag, s = make([TRUCK, {"description": "Nothing.", "objects": [], "events": [], "alerts": [], "summary": ""}])
    ag.process_window(1, static())
    assert ag.stats["skipped_by_gate"] == 1
    ag.process_window(2, noisy(1))
    assert [w["id"] for w in s.search_windows("show all trucks")] == [2]
