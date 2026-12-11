"""Optional REAL telemetry: DJI-style .SRT subtitle files or a CSV (columns: t,altitude,battery,lat,lon,gps_ok). Best-effort parsers."""
import bisect, csv, re

def _num(m):
    return float(m.group(1)) if m else None

def load_telemetry(path):
    rows = load_srt(path) if path.lower().endswith(".srt") else load_csv(path)
    rows.sort(key=lambda r: r["t"])
    return rows

def load_srt(path):
    text = open(path, encoding="utf-8", errors="ignore").read()
    rows = []
    for block in re.split(r"\n\s*\n", text):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->", block)
        if not m:
            continue
        t = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000
        row = {"t": t,
               "lat": _num(re.search(r"latitude\s*:\s*(-?[\d.]+)", block)),
               "lon": _num(re.search(r"longitude\s*:\s*(-?[\d.]+)", block)),
               "altitude": _num(re.search(r"rel_alt\s*:\s*(-?[\d.]+)", block))}
        if any(v is not None for k, v in row.items() if k != "t"):
            rows.append(row)
    return rows

def load_csv(path):
    rows = []
    for r in csv.DictReader(open(path, encoding="utf-8")):
        row = {}
        for k, v in r.items():
            k = k.strip().lower()
            if k == "gps_ok":
                row[k] = str(v).strip().lower() in ("1", "true", "yes", "ok")
            else:
                try:
                    row[k] = float(v)
                except (TypeError, ValueError):
                    pass
        if "t" in row:
            rows.append(row)
    return rows

def telemetry_at(rows, t):
    if not rows:
        return None
    i = bisect.bisect_left([r["t"] for r in rows], t)
    cands = rows[max(0, i - 1): i + 1]
    return min(cands, key=lambda r: abs(r["t"] - t))

def describe(tel):
    if not tel:
        return "none provided"
    parts = []
    if tel.get("altitude") is not None: parts.append(f"altitude {tel['altitude']:.0f} m")
    if tel.get("battery") is not None: parts.append(f"battery {tel['battery']:.0f}%")
    if tel.get("lat") is not None and tel.get("lon") is not None: parts.append(f"position {tel['lat']:.5f},{tel['lon']:.5f}")
    if tel.get("gps_ok") is False: parts.append("GPS LOST")
    return ", ".join(parts) or "none provided"

def hazard_alerts(tel):
    """Deterministic safety checks on real telemetry (cheap, no LLM needed)."""
    out = []
    if not tel:
        return out
    b, alt = tel.get("battery"), tel.get("altitude")
    if b is not None and b < 10:
        out.append(("CRITICAL", f"Drone battery critical ({b:.0f}%)", "Return to dock immediately."))
    elif b is not None and b < 20:
        out.append(("MEDIUM", f"Drone battery low ({b:.0f}%)", "Plan return to dock and recharge."))
    if alt is not None and alt > 120:
        out.append(("HIGH", f"Altitude {alt:.0f} m exceeds the 120 m limit", "Descend to a safe altitude."))
    if tel.get("gps_ok") is False:
        out.append(("HIGH", "GPS signal lost", "Hold position or return to dock using visual navigation."))
    return out
