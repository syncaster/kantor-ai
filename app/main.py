from contextlib import asynccontextmanager
from datetime import date

import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Literal

from . import config, db, llm, media, objek, unduhan
from .agents import seed_agents, start_pipeline
from .worker import advance, start_worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    seed_agents()
    db.requeue_running("render_video")
    db.requeue_running("rakit_objek")
    llm.select(db.get_meta("llm"))  # pilihan terakhir dari dashboard; kosong = ikut .env
    stop = start_worker()
    yield
    stop.set()


app = FastAPI(title="Kantor AI", lifespan=lifespan)
app.mount("/audio", StaticFiles(directory=config.AUDIO_DIR), name="audio")
app.mount("/video", StaticFiles(directory=config.VIDEO_DIR), name="video")
app.mount("/clips", StaticFiles(directory=config.CLIP_DIR), name="clips")
Duration = Literal[25, 30, 45]  # samakan dengan config.DURATIONS
STATIC = config.RES_DIR / "app" / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/state")
def state():
    today = date.today().isoformat()
    decisions = db.list_tasks("needs_approval")
    results = db.list_results() + db.list_objek()
    for x in decisions + results:
        if x.get("type") == "konsep_objek" or x.get("kind") == "objek":
            x["clips"] = objek.clips(x["output"])
            x["auto"] = media.status(x["id"], len(x["output"]["scenes"]))
            key = x["output"].get("clip_key")
            x["images"] = [int(p.stat().st_mtime) if key and (p := media.image_path(key, n)).is_file() else None
                           for n in range(len(x["output"]["scenes"]))]
    return {
        "objek_options": objek.OPTIONS,
        "durations": config.DURATIONS,
        "default_duration": config.DEFAULT_DURATION,
        "llm": llm.current(),
        "media_ready": media.ready(),
        "unduhan": unduhan.status(),
        "llm_choices": llm.choices(),
        "agents": db.list_agents(),
        "decisions": decisions,
        "tasks": db.list_tasks(limit=20),
        "events": db.list_events(),
        "today": {"siap_diunggah": db.count_tasks("render_video", "done", today)
                  + db.count_tasks("rakit_objek", "done", today)},
        "results": sorted(results, key=lambda r: -r["id"]),
    }


class LlmBody(BaseModel):
    id: str


@app.post("/api/llm")
def set_llm(body: LlmBody):
    if not llm.select(body.id):
        raise HTTPException(400, "Model tidak dikenal atau API key-nya belum diisi di .env")
    db.set_meta("llm", body.id)
    db.log_event(None, f"LLM diganti ke {body.id}")
    return {"llm": llm.current()}


class ObjekBody(BaseModel):
    object: str = Field("", max_length=80)
    cast: str = ""
    style: str = ""
    story: str = ""
    personality: str = ""


class StartBody(BaseModel):
    niche: str | None = None
    duration: Duration | None = None
    objek: ObjekBody | None = None  # None = format narasi animasi ikon


@app.post("/api/pipeline")
def new_pipeline(body: StartBody):
    opts = body.objek and {k: v for k, v in body.objek.model_dump().items() if k == "object" or v in objek.OPTIONS[k]}
    return {"task_id": start_pipeline(body.niche or config.DEFAULT_NICHE, body.duration,
                                      opts)}


class DecisionBody(BaseModel):
    choice: int | None = None  # untuk riset: index ide yang dipilih
    duration: Duration | None = None  # untuk riset: ganti durasi


@app.post("/api/tasks/{task_id}/approve")
def approve(task_id: int, body: DecisionBody):
    t = db.get_task(task_id)
    if not t or t["status"] != "needs_approval":
        raise HTTPException(400, "Task tidak sedang menunggu persetujuan")
    if t["type"] == "konsep_objek" and media.busy(task_id):
        raise HTTPException(400, "Agus masih membuat klip, tunggu sampai selesai")
    if t["type"] == "konsep_objek" and not all(objek.clips(t["output"])):
        raise HTTPException(400, "Unggah klip untuk semua scene dulu")
    if t["type"] == "riset_topik" and body.duration:
        db.update_task(task_id, input={**t["input"], "duration": body.duration})
    db.update_task(task_id, status="done")
    db.log_event(t["agent_key"], f"Kamu menyetujui {t['type']} #{task_id}")
    advance(db.get_task(task_id), body.choice)
    return {"ok": True}


@app.post("/api/tasks/{task_id}/reject")
def reject(task_id: int):
    t = db.get_task(task_id)
    if not t or t["status"] != "needs_approval":
        raise HTTPException(400, "Task tidak sedang menunggu persetujuan")
    db.update_task(task_id, status="rejected")
    db.log_event(t["agent_key"], f"Kamu menolak {t['type']} #{task_id}")
    return {"ok": True}


@app.post("/api/tasks/{task_id}/render")
def render(task_id: int):
    """Buat video untuk voiceover yang sudah disetujui (mis. sebelum ada editor video)."""
    t = db.get_task(task_id)
    if not t or t["type"] != "voiceover" or t["status"] != "done":
        raise HTTPException(400, "Hanya voiceover yang sudah disetujui yang bisa dibuat video")
    if any(r["id"] == task_id and r["video"] and r["video"]["status"] in ("queued", "running", "needs_approval")
           for r in db.list_results(limit=1000)):
        raise HTTPException(400, "Video konten ini sedang dibuat atau menunggu keputusanmu")
    return {"task_id": advance(t)}


MAX_CLIP = 200 * 1024 * 1024


@app.put("/api/tasks/{task_id}/clips/{n}")
async def upload_clip(task_id: int, n: int, request: Request):
    t = db.get_task(task_id)
    if not t or t["type"] != "konsep_objek" or t["status"] not in ("needs_approval", "done"):
        raise HTTPException(400, "Konsep ini tidak menerima klip")
    if not 0 <= n < len(t["output"]["scenes"]):
        raise HTTPException(400, "Nomor scene tidak ada")
    if any(r["id"] == task_id and r["video"] and r["video"]["status"] in ("queued", "running")
           for r in db.list_objek(limit=1000)):
        raise HTTPException(400, "Video sedang dirakit, tunggu sampai selesai")
    if media.busy(task_id):
        raise HTTPException(400, "Agus sedang membuat klip otomatis, tunggu sampai selesai")
    tmp, size = config.CLIP_DIR / f"{uuid.uuid4().hex}.part", 0
    try:
        with open(tmp, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_CLIP:
                    raise HTTPException(413, "Klip maksimal 200 MB")
                f.write(chunk)
        try:
            dur, has_video, has_audio = await run_in_threadpool(objek.probe, tmp)
        except (RuntimeError, ValueError):
            raise HTTPException(400, "File bukan video yang bisa dibaca")
        if not has_video or not 1 <= dur <= 60:
            raise HTTPException(400, "Klip harus video berdurasi 1-60 detik")
        try:
            tmp.replace(objek.clip_path(t["output"]["clip_key"], n))
        except PermissionError:
            raise HTTPException(409, "Klip lama sedang diputar, hentikan dulu lalu unggah lagi")
    finally:
        tmp.unlink(missing_ok=True)
    return {"duration": round(dur, 1), "audio": has_audio}


class WatchBody(BaseModel):
    scene: int
    kind: Literal["image", "video"]


@app.post("/api/tasks/{task_id}/watch")
def watch(task_id: int, body: WatchBody):
    """Tunggu unduhan gambar (Gemini) atau klip (Flow) berikutnya di folder Downloads untuk scene ini."""
    t = db.get_task(task_id)
    if not t or t["type"] != "konsep_objek" or t["status"] not in ("needs_approval", "done"):
        raise HTTPException(400, "Konsep ini tidak menerima klip")
    if not 0 <= body.scene < len(t["output"]["scenes"]):
        raise HTTPException(400, "Nomor scene tidak ada")
    if not config.DOWNLOADS_DIR.is_dir():
        raise HTTPException(400, f"Folder unduhan tidak ditemukan: {config.DOWNLOADS_DIR}. Isi DOWNLOADS_DIR di .env")
    if media.busy(task_id):
        raise HTTPException(400, "Agus sedang membuat klip otomatis, tunggu sampai selesai")
    unduhan.start(task_id, body.scene, body.kind)
    return {"ok": True}


@app.post("/api/watch/stop")
def watch_stop():
    unduhan.stop()
    return {"ok": True}


class AutoBody(BaseModel):
    scene: int | None = None  # None = semua scene yang belum punya klip


@app.post("/api/tasks/{task_id}/auto")
def auto_clips(task_id: int, body: AutoBody):
    """Agus membuat gambar (Nano Banana) lalu klip (Gemini Omni) lewat Gemini API."""
    t = db.get_task(task_id)
    if not t or t["type"] != "konsep_objek" or t["status"] not in ("needs_approval", "done"):
        raise HTTPException(400, "Konsep ini tidak menerima klip")
    if not media.ready():
        raise HTTPException(400, "Isi GEMINI_API_KEY di .env dulu")
    if media.busy(task_id):
        raise HTTPException(400, "Agus masih membuat klip untuk konsep ini")
    if any(r["id"] == task_id and r["video"] and r["video"]["status"] in ("queued", "running")
           for r in db.list_objek(limit=1000)):
        raise HTTPException(400, "Video sedang dirakit, tunggu sampai selesai")
    n_scenes = len(t["output"]["scenes"])
    if body.scene is not None:
        if not 0 <= body.scene < n_scenes:
            raise HTTPException(400, "Nomor scene tidak ada")
        scenes = [body.scene]
    else:
        scenes = [n for n, c in enumerate(objek.clips(t["output"])) if not c]
        if not scenes:
            raise HTTPException(400, "Semua scene sudah punya klip")
    media.start(task_id, scenes)
    return {"scenes": scenes}


@app.post("/api/tasks/{task_id}/rakit")
def rakit(task_id: int):
    """Rakit ulang video objek, mis. setelah mengganti klip."""
    t = db.get_task(task_id)
    if not t or t["type"] != "konsep_objek" or t["status"] != "done":
        raise HTTPException(400, "Konsep ini belum siap dirakit")
    if media.busy(task_id):
        raise HTTPException(400, "Agus masih membuat klip, tunggu sampai selesai")
    if any(r["id"] == task_id and r["video"] and r["video"]["status"] in ("queued", "running", "needs_approval")
           for r in db.list_objek(limit=1000)):
        raise HTTPException(400, "Video sedang dirakit atau menunggu keputusanmu")
    return {"task_id": advance(t)}


class RemakeBody(BaseModel):
    duration: Duration


@app.post("/api/tasks/{task_id}/remake")
def remake(task_id: int, body: RemakeBody):
    """Versi baru dari topik yang sama: naskah, suara, dan video dibuat ulang sesuai durasi."""
    t = db.get_task(task_id)
    parent = t and db.get_task(t["parent_task_id"])
    if not t or t["type"] != "voiceover" or not parent or parent["type"] != "tulis_naskah":
        raise HTTPException(400, "Naskah asal konten ini tidak ditemukan")
    tid = db.create_task(parent["agent_key"], "tulis_naskah", {**parent["input"], "duration": body.duration},
                         parent_task_id=parent["parent_task_id"])
    db.log_event(parent["agent_key"], f"Membuat versi {body.duration} detik dari konten #{task_id}")
    return {"task_id": tid}


@app.post("/api/tasks/{task_id}/retry")
def retry(task_id: int):
    t = db.get_task(task_id)
    if not t or t["status"] not in ("failed", "rejected"):
        raise HTTPException(400, "Hanya task gagal/ditolak yang bisa diulang")
    db.update_task(task_id, status="queued", error=None)
    return {"ok": True}
