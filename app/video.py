"""Editor video: audio + naskah + storyboard -> MP4 9:16 (1080x1920, 30 fps).

Gambar dibuat di anim.py, lalu dialirkan ke ffmpeg. Waktu kata berasal dari ElevenLabs;
kalau tidak ada (audio lama), diperkirakan dari panjang teks dan jeda suara.
"""
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import anim, config


def _bin(name: str) -> str:
    folder = config.FFMPEG_DIR
    found = shutil.which(name, path=folder) if folder else shutil.which(name)
    for p in (config.BASE_DIR / "ffmpeg" / f"{name}.exe", Path(rf"C:\ffmpeg\bin\{name}.exe")):
        if not found and p.is_file():  # ffmpeg/ bawaan paket rilis, lalu lokasi pasang umum
            found = str(p)
    if not found:
        raise RuntimeError(f"{name} tidak ditemukan. Pasang ffmpeg atau isi FFMPEG_DIR di .env")
    return found


def _run(args: list, cwd=None, timeout=900) -> subprocess.CompletedProcess:
    r = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"{Path(str(args[0])).stem} gagal: {r.stderr.strip()[-500:]}")
    return r


def duration(path: Path) -> float:
    return float(_run([_bin("ffprobe"), "-v", "error", "-show_entries", "format=duration",
                       "-of", "csv=p=0", path]).stdout.strip())


def _pauses(path: Path) -> list:
    """Titik tengah setiap jeda pendek di audio."""
    err = _run([_bin("ffmpeg"), "-hide_banner", "-nostats", "-i", path, "-af",
                "silencedetect=noise=-35dB:d=0.2", "-f", "null", "-"]).stderr
    out = []
    for end, dur in re.findall(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", err):
        if float(dur) < 2:
            out.append(float(end) - float(dur) / 2)
    return out


def clean(text: str) -> str:
    """Teks polos untuk dibacakan dan ditampilkan: tanpa markdown dan emoji."""
    text = re.sub(r"[*_`#{}\\]", "", text)
    text = "".join(c for c in text if ord(c) < 0x10000 and not 0x2600 <= ord(c) <= 0x27BF and ord(c) != 0xFE0F)
    return re.sub(r"\s+", " ", text).strip()


def sentences(script: str) -> list:
    return [s for s in re.split(r"(?<=[.!?])\s+", clean(script)) if s]


def fit_audio(src: Path, dst: Path, target: float) -> tuple:
    """Sesuaikan tempo (0.85-1.25x, nada tetap) supaya pas `target` detik. Hasil: (tempo, durasi akhir)."""
    dur = duration(src)
    tempo = max(0.85, min(1.25, dur / (target - 0.3)))
    speech = dur / tempo
    final = target if target - 1.5 <= speech <= target else speech + 0.2
    _run([_bin("ffmpeg"), "-y", "-v", "error", "-i", src, "-af", f"atempo={tempo:.5f},apad",
          "-t", f"{final:.3f}", "-b:a", "192k", dst])
    return tempo, round(final, 1)


def estimate_words(script: str, dur: float, pauses: list) -> list:
    """Perkiraan [kata, mulai, selesai] untuk audio tanpa data waktu."""
    sents = sentences(script)
    weight = [len(s) + 6 for s in sents]
    total, acc, bounds, last = sum(weight), 0, [0.0], 0.0
    for w in weight[:-1]:
        acc += w
        guess = dur * acc / total
        near = [p for p in pauses if p > last + 0.4 and abs(p - guess) < 1.2]
        last = min(near, key=lambda p: abs(p - guess)) if near else max(guess, last)
        bounds.append(last)
    bounds.append(dur)
    out = []
    for s, a, b in zip(sents, bounds, bounds[1:]):
        size, t = sum(len(w) + 1 for w in s.split()), a
        for w in s.split():
            end = t + (b - a) * (len(w) + 1) / size
            out.append([w, t, end])
            t = end
    return out


def timeline(script: str, words: list, dur: float) -> tuple:
    """Dari waktu kata -> ([mulai, selesai] tiap kalimat, cue subtitle)."""
    spans, cues, i = [], [], 0
    for s in sentences(script):
        part = words[i:i + len(s.split())]
        i += len(part)
        spans.append([part[0][1], part[-1][2]])
        cur = []
        for w in part:
            if cur and (len(cur) == 4 or len(" ".join(x[0] for x in cur)) + len(w[0]) > 24):
                cues.append([cur[0][1], 0, cur])
                cur = []
            cur.append(w)
        cues.append([cur[0][1], 0, cur])
    for rows in (spans, cues):  # rapat tanpa celah dari 0 sampai akhir
        rows[0][0] = 0.0
        for a, b in zip(rows, rows[1:]):
            a[1] = b[0]
        rows[-1][1] = dur
    return spans, cues


def render(audio_file, script, storyboard, name, hook_text="", words=None, seed=0) -> dict:
    audio = config.AUDIO_DIR / Path(audio_file).name
    if not audio.is_file():
        raise RuntimeError(f"File audio tidak ada: {audio.name}")
    if not sentences(script):
        raise RuntimeError("Naskah kosong")
    dur = duration(audio)
    if not words or [w[0] for w in words] != clean(script).split():
        words = estimate_words(script, dur, _pauses(audio))
    spans, cues = timeline(script, words, dur)
    scenes = [{**anim.normalize(storyboard[i] if i < len(storyboard) else None), "start": a, "end": b}
              for i, (a, b) in enumerate(spans)]
    hook_end = min(max(spans[0][1], 2.5), 4.0)
    out = config.VIDEO_DIR / f"{name}.mp4"
    encode(anim.frames(scenes, cues, clean(hook_text or ""), hook_end, dur, seed), audio, dur, out)
    return {"video_file": out.name, "duration_sec": round(dur, 1)}


def encode(frames, audio, dur, out):
    """Alirkan frame RGB ke ffmpeg bersama audio."""
    # folder sementara: hasil setengah jadi tidak pernah terlihat
    with tempfile.TemporaryDirectory(dir=config.VIDEO_DIR) as tmp:
        tmp = Path(tmp)
        logo, vmap = [], ["-map", "0:v"]
        if config.LOGO_FILE.is_file():
            lw, m = round(anim.W * config.LOGO_WIDTH), config.LOGO_MARGIN
            logo = ["-loop", "1", "-i", str(config.LOGO_FILE.resolve()), "-filter_complex",
                    f"[2:v]scale={lw}:-1,format=rgba[lg];[0:v][lg]overlay=W-w-{m}:H-h-{m}:shortest=1[v]"]
            vmap = ["-map", "[v]"]
        with open(tmp / "log.txt", "wb") as log:
            p = subprocess.Popen(
                [_bin("ffmpeg"), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                 "-s", f"{anim.W}x{anim.H}", "-r", str(anim.FPS), "-i", "-", "-i", str(Path(audio).resolve()),
                 *logo, *vmap, "-map", "1:a:0", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                 "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000",
                 "-t", f"{dur:.3f}", "-movflags", "+faststart", str(tmp / "out.mp4")],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log)
            try:
                for fr in frames:
                    p.stdin.write(fr)
                p.stdin.close()
                code = p.wait(timeout=300)
            except OSError:  # ffmpeg berhenti lebih dulu; alasannya ada di log
                code = p.wait(timeout=30) or 1
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
        if code:
            raise RuntimeError("ffmpeg gagal: " + (tmp / "log.txt").read_text("utf-8", "replace")[-500:])
        os.replace(tmp / "out.mp4", out)
