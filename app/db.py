"""Lapisan database sederhana (SQLite). Semua data disimpan sebagai JSON text."""
import json
import sqlite3
import threading
from datetime import datetime

from .config import DB_PATH

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    id INTEGER PRIMARY KEY,
    key TEXT UNIQUE NOT NULL,          -- id internal: periset, penulis, narator
    name TEXT NOT NULL,                -- nama karyawan: Dewi, Agus, Sinta
    role TEXT NOT NULL,
    system_prompt TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'idle'   -- idle | working | break
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    agent_key TEXT NOT NULL,
    type TEXT NOT NULL,
    input TEXT NOT NULL DEFAULT '{}',
    output TEXT,
    status TEXT NOT NULL DEFAULT 'queued', -- queued|running|needs_approval|done|rejected|failed
    parent_task_id INTEGER,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    agent_key TEXT,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init_db() -> None:
    with _lock, conn() as c:
        c.executescript(SCHEMA)


def _row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for k in ("input", "output"):
        if k in d and d[k]:
            d[k] = json.loads(d[k])
    return d


# ---------- agents ----------
def upsert_agent(key, name, role, system_prompt):
    with _lock, conn() as c:
        c.execute(
            """INSERT INTO agents(key,name,role,system_prompt) VALUES(?,?,?,?)
               ON CONFLICT(key) DO UPDATE SET name=excluded.name, role=excluded.role,
               system_prompt=excluded.system_prompt""",
            (key, name, role, system_prompt),
        )


def list_agents():
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM agents ORDER BY id")]


def get_agent(key):
    with conn() as c:
        r = c.execute("SELECT * FROM agents WHERE key=?", (key,)).fetchone()
        return dict(r) if r else None


def set_agent_status(key, status):
    with _lock, conn() as c:
        c.execute("UPDATE agents SET status=? WHERE key=?", (status, key))


# ---------- tasks ----------
def create_task(agent_key, type_, input_, parent_task_id=None) -> int:
    with _lock, conn() as c:
        cur = c.execute(
            """INSERT INTO tasks(agent_key,type,input,parent_task_id,created_at,updated_at)
               VALUES(?,?,?,?,?,?)""",
            (agent_key, type_, json.dumps(input_, ensure_ascii=False), parent_task_id, now(), now()),
        )
        return cur.lastrowid


def update_task(task_id, **fields):
    for k in ("input", "output"):
        if k in fields:
            fields[k] = json.dumps(fields[k], ensure_ascii=False)
    fields["updated_at"] = now()
    cols = ", ".join(f"{k}=?" for k in fields)
    with _lock, conn() as c:
        c.execute(f"UPDATE tasks SET {cols} WHERE id=?", (*fields.values(), task_id))


def get_task(task_id):
    with conn() as c:
        return _row(c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())


def claim_next_task():
    """Ambil satu task 'queued' paling lama dan tandai 'running' (atomik)."""
    with _lock, conn() as c:
        r = c.execute("SELECT * FROM tasks WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
        if not r:
            return None
        c.execute("UPDATE tasks SET status='running', updated_at=? WHERE id=?", (now(), r["id"]))
        d = _row(r)
        d["status"] = "running"
        return d


def list_tasks(status=None, limit=50):
    with conn() as c:
        if status:
            rows = c.execute(
                "SELECT * FROM tasks WHERE status=? ORDER BY id DESC LIMIT ?", (status, limit)
            )
        else:
            rows = c.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (limit,))
        return [_row(r) for r in rows]


def requeue_running(type_):
    """Kembalikan task yang terputus karena server berhenti ke antrean."""
    with _lock, conn() as c:
        c.execute("UPDATE tasks SET status='queued', updated_at=? WHERE type=? AND status='running'", (now(), type_))


def list_results(limit=20):
    """Voiceover yang sudah disetujui, beserta naskah (induk) dan video terbarunya (anak)."""
    with conn() as c:
        rows = [_row(r) for r in c.execute(
            "SELECT * FROM tasks WHERE type='voiceover' AND status='done' ORDER BY id DESC LIMIT ?", (limit,))]
        out = []
        for t in rows:
            parent = _row(c.execute("SELECT * FROM tasks WHERE id=?", (t["parent_task_id"],)).fetchone())
            vid = _row(c.execute("SELECT * FROM tasks WHERE type='render_video' AND parent_task_id=? "
                                 "ORDER BY id DESC LIMIT 1", (t["id"],)).fetchone())
            o = t["output"] or {}
            out.append({
                "id": t["id"], "title": o.get("title"), "script": o.get("script"),
                "audio_file": o.get("audio_file"), "duration": o.get("duration_sec"),
                "caption": ((parent or {}).get("output") or {}).get("caption"),
                "can_remake": bool(parent and parent["type"] == "tulis_naskah"), "created_at": t["created_at"],
                "hashtags": ((parent or {}).get("output") or {}).get("hashtags") or [],
                "video": vid and {"id": vid["id"], "status": vid["status"], "error": vid["error"],
                                  "updated_at": vid["updated_at"],
                                  "file": (vid["output"] or {}).get("video_file")},
            })
        return out


def list_objek(limit=20):
    """Konsep objek berbicara yang klipnya sudah lengkap, beserta video rakitan terbarunya."""
    with conn() as c:
        rows = [_row(r) for r in c.execute(
            "SELECT * FROM tasks WHERE type='konsep_objek' AND status='done' ORDER BY id DESC LIMIT ?", (limit,))]
        out = []
        for t in rows:
            vid = _row(c.execute("SELECT * FROM tasks WHERE type='rakit_objek' AND parent_task_id=? "
                                 "ORDER BY id DESC LIMIT 1", (t["id"],)).fetchone())
            o = t["output"]
            out.append({
                "id": t["id"], "kind": "objek", "title": o["title"], "audio_file": None, "can_remake": False,
                "script": "\n".join(f"{x['speaker']}: {x['text']}" for s in o["scenes"] for x in s["lines"]),
                "caption": o["caption"], "hashtags": o["hashtags"], "created_at": t["created_at"],
                "duration": ((vid or {}).get("output") or {}).get("duration_sec"), "output": o,
                "video": vid and {"id": vid["id"], "status": vid["status"], "error": vid["error"],
                                  "updated_at": vid["updated_at"], "file": (vid["output"] or {}).get("video_file")},
            })
        return out


def count_tasks(type_, status, since_date):
    with conn() as c:
        return c.execute(
            "SELECT COUNT(*) FROM tasks WHERE type=? AND status=? AND updated_at>=?",
            (type_, status, since_date),
        ).fetchone()[0]


# ---------- events ----------
def log_event(agent_key, message):
    with _lock, conn() as c:
        c.execute(
            "INSERT INTO events(agent_key,message,created_at) VALUES(?,?,?)",
            (agent_key, message, now()),
        )


def list_events(limit=30):
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))]


# ---------- meta ----------
def get_meta(k):
    with conn() as c:
        r = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r[0] if r else None


def set_meta(k, v):
    with _lock, conn() as c:
        c.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))
