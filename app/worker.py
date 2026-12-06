"""Worker loop: ambil task 'queued', jalankan agent-nya, lanjutkan pipeline.

Juga menjalankan jadwal harian (DAILY_RUN_HOUR) sederhana.
Untuk produksi, bagian ini bisa diganti Celery/RQ + cron.
"""
import threading
import time
import traceback
from datetime import datetime

from . import config, db
from .agents import HANDLERS, PIPELINE, build_next_input, next_type, start_pipeline

POLL_SECONDS = 2


def advance(task, choice=None):
    """Buat task berikutnya dari task yang sudah selesai/disetujui."""
    nxt = next_type(task)
    if not nxt:
        db.log_event(None, f"Konten '{task['output'].get('title', '')}' siap diunggah 🎉")
        return None
    agent_key = PIPELINE[nxt]["agent"]
    tid = db.create_task(agent_key, nxt, build_next_input(task, choice), parent_task_id=task["id"])
    db.log_event(agent_key, f"Dapat tugas baru: {nxt}")
    return tid


def run_task(task):
    agent = db.get_agent(task["agent_key"])
    step = PIPELINE[task["type"]]
    db.set_agent_status(agent["key"], "working")
    db.log_event(agent["key"], f"{agent['name']} mulai mengerjakan {task['type']}")
    try:
        output = HANDLERS[task["type"]](agent, task)
        if step["needs_approval"]:
            db.update_task(task["id"], output=output, status="needs_approval")
            db.log_event(agent["key"], f"{agent['name']} selesai, menunggu keputusanmu")
        else:
            db.update_task(task["id"], output=output, status="done")
            db.log_event(agent["key"], f"{agent['name']} selesai {task['type']}")
            advance(db.get_task(task["id"]))
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        db.update_task(task["id"], status="failed", error=str(e))
        db.log_event(agent["key"], f"{agent['name']} gagal: {e}")
    finally:
        db.set_agent_status(agent["key"], "idle")


def check_schedule():
    if config.DAILY_RUN_HOUR is None:
        return
    now = datetime.now()
    today = now.date().isoformat()
    if now.hour >= config.DAILY_RUN_HOUR and db.get_meta("last_daily_run") != today:
        db.set_meta("last_daily_run", today)
        start_pipeline(config.DEFAULT_NICHE, objek_opts={})


def loop(stop: threading.Event):
    while not stop.is_set():
        try:
            check_schedule()
            task = db.claim_next_task()
            if task:
                run_task(task)
                continue
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        stop.wait(POLL_SECONDS)


def start_worker() -> threading.Event:
    stop = threading.Event()
    threading.Thread(target=loop, args=(stop,), daemon=True, name="worker").start()
    return stop
