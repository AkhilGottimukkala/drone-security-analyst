"""SQLite store + frame-by-frame (window-by-window) index. FTS5 with porter stemming (falls back to LIKE)."""
import json, re, sqlite3

STOP = {"show", "all", "me", "the", "a", "an", "of", "events", "event", "what", "were", "in", "at", "was", "is", "there",
        "any", "did", "do", "when", "how", "many", "times", "video", "and", "to", "which", "who", "happened"}

def fmt_t(sec):
    sec = int(sec)
    return f"{sec // 60:02d}:{sec % 60:02d}"

SCHEMA = """
CREATE TABLE IF NOT EXISTS windows(id INTEGER PRIMARY KEY, t_start REAL, t_end REAL, clock TEXT, description TEXT,
    objects_json TEXT, summary TEXT, skipped INT, latency REAL, thumb TEXT, search_text TEXT);
CREATE TABLE IF NOT EXISTS sightings(id INTEGER PRIMARY KEY AUTOINCREMENT, window_id INT, t REAL, entity_id TEXT, location TEXT, activity TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, window_id INT, t REAL, type TEXT, entity_id TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY AUTOINCREMENT, window_id INT, t REAL, clock TEXT, severity TEXT, category TEXT,
    message TEXT, recommendation TEXT, evidence TEXT, entity_id TEXT, confidence REAL, source TEXT);
CREATE TABLE IF NOT EXISTS entities(id TEXT PRIMARY KEY, type TEXT, description TEXT, first_seen REAL, last_seen REAL,
    appearances INT, entries INT, last_location TEXT, last_activity TEXT);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""

class Store:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        try:
            self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS windows_fts USING fts5(search_text, tokenize='porter')")
            self.fts = True
        except sqlite3.OperationalError:
            self.fts = False

    def _rows(self, sql, args=()):
        return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    # ---- writes ----
    def add_window(self, w):
        self.db.execute("INSERT OR REPLACE INTO windows VALUES(:id,:t_start,:t_end,:clock,:description,:objects_json,:summary,:skipped,:latency,:thumb,:search_text)", w)
        if self.fts:
            self.db.execute("DELETE FROM windows_fts WHERE rowid=?", (w["id"],))
            self.db.execute("INSERT INTO windows_fts(rowid, search_text) VALUES(?,?)", (w["id"], w["search_text"]))

    def add_sighting(self, **s):
        self.db.execute("INSERT INTO sightings(window_id,t,entity_id,location,activity) VALUES(:window_id,:t,:entity_id,:location,:activity)", s)

    def add_event(self, **e):
        self.db.execute("INSERT INTO events(window_id,t,type,entity_id,detail) VALUES(:window_id,:t,:type,:entity_id,:detail)", e)

    def add_alert(self, **a):
        self.db.execute("INSERT INTO alerts(window_id,t,clock,severity,category,message,recommendation,evidence,entity_id,confidence,source) "
                        "VALUES(:window_id,:t,:clock,:severity,:category,:message,:recommendation,:evidence,:entity_id,:confidence,:source)", a)

    def save_entities(self, entities):
        self.db.execute("DELETE FROM entities")
        for e in entities.values():
            self.db.execute("INSERT INTO entities VALUES(:id,:type,:description,:first_seen,:last_seen,:appearances,:entries,:last_location,:last_activity)", e)

    def set_meta(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, json.dumps(value)))

    def commit(self):
        self.db.commit()

    # ---- reads ----
    def get_meta(self, key, default=None):
        r = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else default

    def get_windows(self, t_from=0, t_to=1e12):
        return self._rows("SELECT * FROM windows WHERE t_end>=? AND t_start<=? ORDER BY t_start", (t_from, t_to))

    def search_windows(self, text, limit=8):
        toks = [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP]
        if not toks:
            return []
        if self.fts:
            q = " OR ".join(f'"{t}"' for t in toks)
            return self._rows("SELECT w.* FROM windows_fts JOIN windows w ON w.id=windows_fts.rowid WHERE windows_fts MATCH ? ORDER BY rank LIMIT ?", (q, limit))
        sql = "SELECT * FROM windows WHERE " + " OR ".join("search_text LIKE ?" for _ in toks) + " ORDER BY t_start LIMIT ?"
        return self._rows(sql, [f"%{t}%" for t in toks] + [limit])

    def get_alerts(self, severity=None):
        if severity:
            return self._rows("SELECT * FROM alerts WHERE severity=? ORDER BY t, id", (severity,))
        return self._rows("SELECT * FROM alerts ORDER BY t, id")

    def entities(self):
        return self._rows("SELECT * FROM entities ORDER BY first_seen")

    def find_entities(self, term):
        like = f"%{term.lower()}%"
        return self._rows("SELECT * FROM entities WHERE lower(type||' '||description) LIKE ? ORDER BY first_seen", (like,))

    def get_sightings(self, entity_id=None, t_from=0, t_to=1e12):
        sql = ("SELECT s.*, e.type, e.description FROM sightings s JOIN entities e ON e.id=s.entity_id "
               "WHERE s.t>=? AND s.t<=?")
        args = [t_from, t_to]
        if entity_id:
            sql += " AND s.entity_id=?"; args.append(entity_id)
        return self._rows(sql + " ORDER BY s.t", args)

    def get_events(self, t_from=0, t_to=1e12):
        return self._rows("SELECT * FROM events WHERE t>=? AND t<=? ORDER BY t, id", (t_from, t_to))
