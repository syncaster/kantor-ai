"""Agus membuat gambar dan klip tiap scene langsung lewat Gemini API (pengganti salin-tempel ke Gemini dan Flow).

Gambar: model Nano Banana (GEMINI_IMAGE_MODEL). Video: Gemini Omni (GEMINI_VIDEO_MODEL), image-to-video 9:16
dengan suara. Keduanya lewat endpoint Interactions. Scene 1 dibuat dulu, lalu gambarnya dilampirkan sebagai
referensi ke scene lain supaya karakter dan lokasi konsisten.

Berjalan di thread sendiri (bukan worker) supaya pipeline lain tetap jalan selama video dibuat.
"""
import base64
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx

from . import config, db, objek

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
TIMEOUT = httpx.Timeout(900.0, connect=30.0)  # video bisa beberapa menit
VIDEO_WORKERS = 3                             # klip dibuat paralel, sisanya antre

_lock = threading.Lock()
_jobs = {}  # (task_id, scene) -> {"step": "...", "error": "..."}


def ready() -> bool:
    return config.AUTO_CLIP_API and bool(config.GEMINI_API_KEY.strip())


def image_path(key, n):
    return config.CLIP_DIR / f"{key}_{n}.png"


def _headers():
    return {"x-goog-api-key": config.GEMINI_API_KEY, "Api-Revision": "2026-05-20"}


def _find(obj, kind):
    """Cari blok konten {type: kind, data|uri} di mana pun dalam respons."""
    if isinstance(obj, dict):
        if obj.get("type") == kind and (obj.get("data") or obj.get("uri")):
            return obj
        obj = list(obj.values())
    if isinstance(obj, list):
        for x in obj:
            if (hit := _find(x, kind)) is not None:
                return hit
    return None


def _interact(model, parts, response_format, kind) -> bytes:
    r = httpx.post(URL, headers=_headers(), json={"model": model, "input": parts, "response_format": response_format},
                   timeout=TIMEOUT)
    if r.status_code == 429 and "limit: 0" in r.text:
        raise RuntimeError(f"Model {model} tidak tersedia di Free Tier. Aktifkan billing untuk project API key ini "
                           "di aistudio.google.com/apikey, lalu coba lagi.")
    if r.status_code == 429:
        raise RuntimeError(f"Kuota/batas permintaan {model} habis untuk sementara. Tunggu sebentar lalu coba lagi.")
    if r.is_error:
        raise RuntimeError(f"Gemini {kind} HTTP {r.status_code}: {r.text[:400]}")
    data = r.json()
    deadline = time.time() + 900
    # jaga-jaga kalau interaksi dikembalikan belum selesai
    while data.get("status") in ("in_progress", "queued", "running") and data.get("id") and time.time() < deadline:
        time.sleep(10)
        g = httpx.get(f"{URL}/{data['id']}", headers=_headers(), timeout=TIMEOUT)
        if g.is_error:
            raise RuntimeError(f"Gemini {kind} HTTP {g.status_code}: {g.text[:400]}")
        data = g.json()
    if data.get("status") in ("failed", "cancelled"):
        raise RuntimeError(f"Gemini gagal membuat {kind}: {str(data.get('error') or data)[:400]}")
    block = _find(data.get("steps") or data.get("outputs") or data, kind)
    if block is None:
        raise RuntimeError(f"Gemini tidak mengembalikan {kind} (mungkin diblokir filter keamanan): {str(data)[:300]}")
    if block.get("data"):
        return base64.b64decode(block["data"])
    d = httpx.get(block["uri"], headers=_headers(), params={"alt": "media"}, timeout=TIMEOUT, follow_redirects=True)
    if d.is_error:
        raise RuntimeError(f"Gagal mengunduh {kind}: HTTP {d.status_code}")
    return d.content


def _part(raw, mime):
    return {"type": "image", "data": base64.b64encode(raw).decode(), "mime_type": mime}


def make_image(prompt, ref: bytes | None) -> bytes:
    parts = [{"type": "text", "text": prompt}] + ([_part(ref, "image/png")] if ref else [])
    return _interact(config.GEMINI_IMAGE_MODEL, parts, {"type": "image", "aspect_ratio": "9:16"}, "image")


def make_clip(prompt, frame: bytes) -> bytes:
    parts = [_part(frame, "image/png"), {"type": "text", "text": prompt}]
    return _interact(config.GEMINI_VIDEO_MODEL, parts,
                     {"type": "video", "aspect_ratio": "9:16", "duration": f"{objek.CLIP_SEC}s"}, "video")


# ---------- pekerjaan latar belakang ----------
def _set(tid, n, **v):
    with _lock:
        _jobs[(tid, n)] = v


def status(task_id, n_scenes) -> list:
    """Per scene: {"step", "error"} atau None kalau tidak ada pekerjaan."""
    with _lock:
        return [_jobs.get((task_id, n)) for n in range(n_scenes)]


def busy(task_id) -> bool:
    with _lock:
        return any(k[0] == task_id and v.get("step") for k, v in _jobs.items())


def _save_clip(path, raw):
    tmp = config.CLIP_DIR / f"{uuid.uuid4().hex}.part"
    tmp.write_bytes(raw)
    try:
        dur, has_video, _ = objek.probe(tmp)
        if not has_video or dur < 1:
            raise RuntimeError("Hasil Gemini bukan video yang bisa dibaca")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _image(o, n, ref):
    p = image_path(o["clip_key"], n)
    raw = make_image(o["prompts"][n]["image"], ref)
    p.write_bytes(raw)
    return raw


def _scene_video(tid, o, n, frame):
    try:
        _set(tid, n, step="Membuat video…")
        _save_clip(objek.clip_path(o["clip_key"], n), make_clip(o["prompts"][n]["video"], frame))
        _set(tid, n)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        _set(tid, n, error=str(e)[:300])


def _run(tid, scenes):
    o = db.get_task(tid)["output"]
    agent = "penulis"
    db.log_event(agent, f"Agus mulai membuat {len(scenes)} klip otomatis untuk #{tid}")
    frames = {}
    # gambar berurutan: scene 1 dulu sebagai referensi karakter
    ref_file = image_path(o["clip_key"], 0)
    for n in sorted(set(scenes) | ({0} if not ref_file.is_file() else set())):
        try:
            _set(tid, n, step="Membuat gambar…")
            ref = None if n == 0 else ref_file.read_bytes()
            frames[n] = _image(o, n, ref)
            if n in scenes:
                _set(tid, n, step="Menunggu antrean video…")
            else:
                _set(tid, n)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            _set(tid, n, error=str(e)[:300])
            if n == 0:  # tanpa gambar referensi, scene lain tidak bisa konsisten
                for m in scenes:
                    if m != 0:
                        _set(tid, m, error="Gambar scene 1 gagal dibuat")
                db.log_event(agent, f"Agus gagal membuat gambar scene 1 #{tid}: {e}")
                return
    with ThreadPoolExecutor(VIDEO_WORKERS) as pool:
        for n in scenes:
            if n in frames:
                pool.submit(_scene_video, tid, o, n, frames[n])
    with _lock:
        bad = [n + 1 for n in scenes if _jobs.get((tid, n), {}).get("error")]
    db.log_event(agent, f"Agus selesai membuat klip #{tid}" + (f", gagal di scene {bad}" if bad else ""))


def start(task_id, scenes) -> None:
    for n in scenes:
        _set(task_id, n, step="Antre…")
    threading.Thread(target=_run, args=(task_id, scenes), daemon=True, name=f"media-{task_id}").start()
