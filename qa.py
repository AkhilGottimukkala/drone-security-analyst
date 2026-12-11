"""Follow-up questions. Retrieval (index + entity table + alerts + running summary) -> same single VLM answers in text."""
import re
from store import fmt_t

SYSTEM = ("You are a drone security analyst answering questions about a monitored video. Use ONLY the facts provided. "
          "Cite timestamps (mm:ss). If the facts do not contain the answer, say so. Be concise.")

def _alerts_text(alerts):
    return "\n".join(f"- {fmt_t(a['t'])} [{a['severity']}] {a['message']} -> {a['recommendation']} (evidence: {a['evidence']})" for a in alerts) or "- none"

def build_facts(store, question):
    ql = question.lower()
    m = re.search(r"(\d{1,2}):(\d{2})\s*(?:-|to|and|until)\s*(\d{1,2}):(\d{2})", ql)
    parts = [f"RUNNING SUMMARY: {store.get_meta('running_summary', '') or '(none)'}"]
    if m:
        t0, t1 = int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4))
        wins = store.get_windows(t0, t1)
    else:
        wins = store.search_windows(question)
    if re.search(r"\b(object|objects|entities|who|what was in)\b", ql):
        parts.append("ENTITIES:\n" + "\n".join(f"- {e['id']} {e['type']}: {e['description']} (first {fmt_t(e['first_seen'])}, last {fmt_t(e['last_seen'])}, "
                                              f"seen in {e['appearances']} windows, entered {e['entries']}x)" for e in store.entities()))
    if re.search(r"\b(alert|alerts|suspicious|threat|danger|risk|unusual|wrong|recommend|recommendation)\b", ql):
        parts.append("ALERTS:\n" + _alerts_text(store.get_alerts()))
    if wins:
        parts.append("RELEVANT WINDOWS:\n" + "\n".join(f"- {fmt_t(w['t_start'])}-{fmt_t(w['t_end'])}: {w['description']}" for w in wins))
    else:
        parts.append("RELEVANT WINDOWS: none matched")
    if len(parts) == 2 and not wins:
        parts.append("ENTITIES:\n" + "\n".join(f"- {e['id']} {e['type']}: {e['description']}" for e in store.entities()))
    return "\n\n".join(parts)

def answer(store, question, vlm=None):
    facts = build_facts(store, question)
    if vlm:
        try:
            return vlm.chat(SYSTEM, [{"type": "text", "text": f"FACTS:\n{facts}\n\nQUESTION: {question}"}], 400)
        except Exception:
            pass
    return facts

def video_summary(store, vlm, running_summary=""):
    alerts = store.get_alerts()
    if vlm and running_summary:
        try:
            return vlm.chat("You write one-sentence video summaries for property owners.",
                            [{"type": "text", "text": f"Summary so far: {running_summary}\nAlerts raised: {len(alerts)}; most serious: "
                              f"{max(alerts, key=lambda a: ('LOW','MEDIUM','HIGH','CRITICAL').index(a['severity']))['message'] if alerts else 'none'}.\n"
                              "Write exactly ONE sentence summarising the video and its security relevance."}], 120)
        except Exception:
            pass
    return (running_summary.split(". ")[0] + ".") if running_summary else "No summary available."
