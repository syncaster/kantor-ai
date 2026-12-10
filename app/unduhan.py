"""Impor otomatis dari folder Downloads.

Saat pengguna menekan tombol Gemini/Flow di dashboard, kita mulai "menunggu unduhan" untuk scene itu.
File gambar/video pertama yang muncul di Downloads setelahnya dipasang ke scene tersebut (disalin,
file aslinya tidak diubah). Hanya satu scene yang ditunggu pada satu waktu.
"""
import io
import threading
import time
import traceback

from . import config, db, media, objek

EXT = {"image": {".png", ".jpg", ".jpeg", ".webp"}, "video": {".mp4", ".mov", ".webm", ".m4v"}}
WAIT_SEC = 20 * 60

_lock = threading.Lock()
_watch = None   # {"task_id", "scene", "kind", "since", "seen": {path: size}}
_last = None    # hasil terakhir untuk ditampilkan: {"task_id", "scene", "kind", "ok"|"error", "file"}
_thread = None


def start(task_id, scene, kind):
    global _watch, _last, _thread
    with _lock:
        _watch = {"task_id": task_id, "scene": scene, "kind": kind, "since": time.time(), "seen": {}}
        _last = None
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, daemon=True, name="unduhan")
            _thread.start()


def stop():
    global _watch
    with _lock:
        _watch = None


def status():
    with _lock:
        w = _watch and {k: _watch[k] for k in ("task_id", "scene", "kind")}
        return {"watch": w, "last": _last, "folder": str(config.DOWNLOADS_DIR)}


def _candidate(w):
    """File baru paling akhir yang ukurannya sudah stabil (unduhan selesai)."""
    files = [p for p in config.DOWNLOADS_DIR.iterdir()
             if p.is_file() and p.suffix.lower() in EXT[w["kind"]] and p.stat().st_mtime >= w["since"] - 2]
    for p in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True):
        size = p.stat().st_size
        stable = size > 0 and w["seen"].get(p) == size
        w["seen"][p] = size
        if stable:
            return p
    return None


def _import(w, path):
    from PIL import Image
    t = db.get_task(w["task_id"])
    if not t or t["type"] != "konsep_objek" or t["status"] not in ("needs_approval", "done"):
        raise RuntimeError("Konsep ini sudah tidak menerima klip")
    key = t["output"]["clip_key"]
    if w["kind"] == "image":
        with Image.open(io.BytesIO(path.read_bytes())) as im:
            im.convert("RGB").save(media.image_path(key, w["scene"]), "PNG")
    else:
        try:
            media._save_clip(objek.clip_path(key, w["scene"]), path.read_bytes())
        except PermissionError:
            raise RuntimeError("Klip lama sedang diputar di dashboard, hentikan dulu lalu tekan tombol Flow lagi")
        except (RuntimeError, ValueError, KeyError):
            raise RuntimeError(f"{path.name} bukan video yang bisa dibaca, unduh ulang dari Flow")


def _loop():
    global _watch, _last
    while True:
        time.sleep(1.5)
        with _lock:
            w = _watch
        if w is None:
            continue
        if time.time() - w["since"] > WAIT_SEC:
            with _lock:
                if _watch is w:
                    _watch, _last = None, {**{k: w[k] for k in ("task_id", "scene", "kind")},
                                           "error": "Tidak ada unduhan dalam 20 menit, tekan tombolnya lagi."}
            continue
        try:
            path = _candidate(w)
            if path is None:
                continue
            _import(w, path)
            res = {"ok": True, "file": path.name}
            db.log_event("penulis", f"{'Gambar' if w['kind'] == 'image' else 'Klip'} scene {w['scene'] + 1} "
                                    f"#{w['task_id']} diambil dari Downloads ({path.name})")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            res = {"error": str(e)[:300]}
        with _lock:
            if _watch is w:
                _watch, _last = None, {**{k: w[k] for k in ("task_id", "scene", "kind")}, **res}
