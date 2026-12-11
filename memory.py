"""Context across the whole video, kept SMALL so the prompt size is constant however long the video is:
rolling summary (<=120 words, rewritten by the model each window) + entity table + last few alerts."""

class Memory:
    def __init__(self, max_entities=15, max_alerts=8):
        self.summary, self.entities, self.recent_alerts = "", {}, []
        self.max_entities, self.max_alerts, self._n = max_entities, max_alerts, 0

    def prompt_block(self):
        lines = [f"RUNNING SUMMARY OF THE VIDEO SO FAR: {self.summary or '(video just started)'}"]
        ents = sorted(self.entities.values(), key=lambda e: -e["last_seen"])[: self.max_entities]
        if ents:
            lines.append("KNOWN ENTITIES (reuse the id if it is the same object):")
            for e in sorted(ents, key=lambda e: e["id"]):
                lines.append(f"- {e['id']}: {e['type']}, {e['description']}; last seen {e['last_seen']:.0f}s at {e['last_location'] or '?'} "
                             f"({e['last_activity'] or '?'}); appeared in {e['appearances']} window(s), entered {e['entries']}x")
        if self.recent_alerts:
            lines.append("RECENT ALERTS (do not repeat unless the situation changed or escalated):")
            lines += [f"- t={a['t']:.0f}s [{a['severity']}] {a['message']}" for a in self.recent_alerts[-self.max_alerts:]]
        return "\n".join(lines)

    def _resolve(self, eid, tmp):
        if not eid or str(eid).lower() in ("null", "none"):
            return None
        eid = str(eid).strip()
        if eid in self.entities:
            return eid
        if eid not in tmp:
            self._n += 1
            tmp[eid] = f"E{self._n}"
        return tmp[eid]

    def update(self, parsed, t0, t1):
        """Merge a parsed model response into memory; returns the response with REAL entity ids."""
        tmp = {}
        for o in parsed["objects"]:
            eid = self._resolve(o.get("entity_id"), tmp) or self._resolve(f"auto{len(tmp)}", tmp)
            o["entity_id"] = eid
            e = self.entities.setdefault(eid, {"id": eid, "type": str(o.get("type", "other")), "description": str(o.get("description", "")),
                                               "first_seen": t0, "last_seen": t1, "appearances": 0, "entries": 0,
                                               "last_location": "", "last_activity": ""})
            e["appearances"] += 1
            e["last_seen"] = t1
            e["last_location"] = str(o.get("location", e["last_location"]))
            e["last_activity"] = str(o.get("activity", e["last_activity"]))
            if o.get("description"):
                e["description"] = str(o["description"])
        for ev in parsed["events"]:
            ev["entity_id"] = self._resolve(ev.get("entity_id"), tmp)
            if str(ev.get("type", "")).lower() == "entered" and ev["entity_id"] in self.entities:
                self.entities[ev["entity_id"]]["entries"] += 1
        for a in parsed["alerts"]:
            a["entity_id"] = self._resolve(a.get("entity_id"), tmp)
        if parsed.get("summary"):
            self.summary = parsed["summary"][:900]
        return parsed

    def remember_alert(self, a):
        self.recent_alerts.append(a)
        self.recent_alerts = self.recent_alerts[-self.max_alerts:]
