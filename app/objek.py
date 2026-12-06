"""Format "objek berbicara": konsep cerita -> prompt gambar & video -> rakit klip jadi satu video.

Klip dibuat pengguna di Gemini + Google Flow lalu diunggah lewat dashboard. Deskripsi karakter,
suara, dan lokasi disalin persis ke setiap prompt supaya konsisten antar-scene.
"""
import json
import re
import tempfile
import uuid
from pathlib import Path

from . import anim, config, llm, video

CLIP_SEC = 6
SUB_Y = 1440  # lebih rendah dari format narasi supaya tidak menutupi karakter
SCENES = {25: 4, 30: 5, 45: 8}  # klip ~6 detik; selisih kecil dirapikan lewat tempo saat dirakit
MAX_WORDS = 16                  # dialog per klip supaya muat diucapkan
OPTIONS = {
    "cast": ["Satu objek", "Dua objek"],
    "style": ["Cute 3D cinematic", "Realistic 3D cinematic", "Clay stop-motion", "Soft felt puppet"],
    "story": ["Hook → konflik → twist", "Edukasi", "Komedi", "Curhat objek"],
    "personality": ["Otomatis", "Kocak", "Sombong", "Galak", "Panikan", "Polos", "Bijaksana", "Suka mengeluh"],
}
CHAR_FIELDS = ("name", "look", "voice", "personality")


def _text(v):
    return " ".join(str(v).split()) if isinstance(v, (str, int, float)) else ""


def check(c, n_scenes, n_chars):
    """Kembalikan (konsep rapi, masalah). Masalah kosong berarti siap dipakai."""
    if not isinstance(c, dict):
        return None, "Jawaban harus objek JSON."
    chars = [{k: _text(x.get(k)) for k in CHAR_FIELDS} for x in c.get("characters") or [] if isinstance(x, dict)]
    names = [x["name"] for x in chars]
    scenes = []
    for s in c.get("scenes") or []:
        if isinstance(s, dict):
            lines = [{"speaker": _text(x.get("speaker")), "text": video.clean(_text(x.get("text")))}
                     for x in s.get("lines") or [] if isinstance(x, dict)]
            scenes.append({"title": _text(s.get("title")), "action": _text(s.get("action")),
                           "expression": _text(s.get("expression")), "camera": _text(s.get("camera")),
                           "lines": [x for x in lines if x["text"]]})
    out = {k: _text(c.get(k)) for k in ("title", "synopsis", "environment", "hook_text", "caption")}
    out.update(characters=chars, scenes=scenes,
               hashtags=[_text(h) for h in c.get("hashtags") or [] if _text(h)])
    bad = []
    if len(chars) != n_chars or not all(all(x.values()) for x in chars) or len(set(names)) != len(names):
        bad.append(f"characters harus tepat {n_chars}, nama berbeda, semua field terisi.")
    if len(scenes) != n_scenes:
        bad.append(f"scenes harus tepat {n_scenes}.")
    for i, s in enumerate(scenes, 1):
        words = sum(len(x["text"].split()) for x in s["lines"])
        if not s["lines"] or not s["action"]:
            bad.append(f"Scene {i}: action dan lines wajib diisi.")
        elif words > MAX_WORDS:
            bad.append(f"Scene {i}: dialog {words} kata, maksimal {MAX_WORDS}.")
        if any(x["speaker"] not in names for x in s["lines"]):
            bad.append(f"Scene {i}: speaker harus salah satu dari {names}.")
    if not out["title"] or not out["environment"]:
        bad.append("title dan environment wajib diisi.")
    return out, " ".join(bad)


FRAMING = ("FRAMING (9:16 portrait, very important):\nTall portrait frame, never landscape. Every character is fully visible "
           "from top to feet, including handles, arms and accessories, inside the central 75% of the width with clear "
           "space on both sides. With two characters, place them close together and slightly staggered in depth. "
           "Camera pulled back enough that nothing is cropped. Characters stand in the middle third of the frame height; "
           "the bottom third is only table, floor or foreground.")


def prompts(c, style):
    """Prompt gambar dan video tiap scene (dirakit kode, bukan LLM, supaya DNA identik)."""
    chars = "\n".join(f"- {x['name']}: {x['look']}" for x in c["characters"])
    voices = "\n".join(f"- {x['name']}: {x['voice']} Personality: {x['personality']}." for x in c["characters"])
    out = []
    for i, s in enumerate(c["scenes"]):
        ref = "" if i == 0 else ("Use the attached Scene 1 image as the exact reference for character design, "
                                 "location and lighting.\n\n")
        look = f"CHARACTERS (keep identical in every scene):\n{chars}\n\nLOCATION (keep identical):\n{c['environment']}"
        image = (f"{style} still frame, 9:16 portrait aspect ratio.\n\n{FRAMING}\n\n{ref}{look}\n\n"
                 f"SCENE:\n{s['action']}\n\nEXPRESSIONS:\n{s['expression'] or 'Expressive, matching the action'}\n\n"
                 f"CAMERA:\n{s['camera'] or 'Medium shot'}\n\n"
                 "Every character has clearly visible eyes and mouth. "
                 "No text, subtitles, logos, brands, or watermarks.")
        dialog = "\n".join(f"{x['speaker']} says in Indonesian: \"{x['text']}\"" for x in s["lines"])
        clip = (f"{style} animated video, vertical 9:16, {CLIP_SEC} seconds. Use the attached image as the first frame; "
                f"do not change any character or the location.\n\n{FRAMING}\nKeep every character in frame for the whole clip.\n\n{look}\n\nVOICES (keep identical in every scene):\n{voices}\n\n"
                f"ACTION:\n{s['action']}\n\nEXPRESSIONS:\n{s['expression'] or 'Expressive, matching the dialogue'}\n\n"
                f"CAMERA:\n{s['camera'] or 'Medium shot, gentle push-in'}\n\n"
                f"DIALOGUE (exact words, in this order, one speaker at a time, accurate lip-sync, starts immediately and "
                f"ends before the last half second):\n{dialog}\n\n"
                "Only the speaking character moves its mouth. No narrator, no extra dialogue, no background music, "
                "no on-screen text or subtitles.")
        out.append({"image": image, "video": clip})
    return out


def handle_konsep(agent, task):
    i = task["input"]
    dur = i.get("duration") or config.DEFAULT_DURATION
    opt = i.get("objek") or {}
    n_scenes, n_chars = SCENES[dur], 1 if opt.get("cast") == OPTIONS["cast"][0] else 2
    style = opt.get("style") or OPTIONS["style"][0]
    payload = {"task": "konsep_objek", "topic": i.get("topic"), "niche": i.get("niche"),
               "main_object": opt.get("object") or "pilih sendiri yang paling cocok dengan topik",
               "character_count": n_chars, "story_format": opt.get("story") or OPTIONS["story"][0],
               "main_personality": opt.get("personality") or OPTIONS["personality"][0],
               "scene_count": n_scenes, "max_words_per_scene": MAX_WORDS}
    for _ in range(2):  # kuota gratis terbatas: satu kali perbaikan saja
        c, bad = check(llm.chat_json(PROMPT, payload), n_scenes, n_chars)
        if not bad:
            return {**c, "duration": dur, "style": style, "clip_key": uuid.uuid4().hex, "prompts": prompts(c, style)}
        payload = {**payload, "previous": c, "revision": bad}
    raise RuntimeError("Konsep belum sesuai, coba Ulangi: " + bad[:300])


PROMPT = (
    "Kamu Agus, penulis cerita video TikTok dengan benda/organ/makanan hidup yang berbicara dalam Bahasa Indonesia "
    "santai. Buat konsep orisinal; jangan meniru karakter, merek, atau tokoh yang sudah ada. Aturan:\n"
    "1. Tepat character_count karakter dan scene_count scene. Cerita mengikuti story_format dan membahas topic.\n"
    "2. Scene 1 adalah HOOK: kalimat pertama langsung konflik atau fakta mengejutkan, maksimal 10 kata, tanpa sapaan. "
    "Scene terakhir berisi twist atau jawaban, yang membuat orang ingin komentar.\n"
    "3. Karakter berbicara sebagai dirinya ('aku'). Total dialog per scene 10 sampai max_words_per_scene kata, "
    "1-2 baris. Fakta harus benar, jangan mengarang data atau klaim kesehatan.\n"
    "4. characters.look (bahasa Inggris) sangat rinci: bentuk, ukuran, warna, bahan, mata, mulut, tangan, kaki, aksesori. "
    "characters.voice (bahasa Inggris): adult voice, gender, pitch, tone, tempo, Indonesian accent; tiap karakter beda. "
    "environment, action, expression, camera ditulis dalam bahasa Inggris. Semua scene di lokasi yang sama.\n"
    "5. speaker sama persis dengan characters.name. lines.text hanya kata yang diucapkan.\n"
    "6. hook_text: teks besar di layar, maksimal 6 kata. caption: 1-2 kalimat pemancing komentar tanpa hashtag.\n"
    'Format: {"title":"","synopsis":"","hook_text":"","caption":"","hashtags":["#"],"environment":"",'
    '"characters":[{"name":"","look":"","voice":"","personality":""}],'
    '"scenes":[{"title":"","action":"","expression":"","camera":"","lines":[{"speaker":"","text":""}]}]}'
)


# ---------- klip unggahan ----------
def clip_path(key, n) -> Path:
    return config.CLIP_DIR / f"{key}_{n}.mp4"


def clips(output) -> list:
    """Per scene: waktu ubah file (untuk cache) atau None kalau belum diunggah."""
    key = (output or {}).get("clip_key")
    paths = [clip_path(key, n) for n in range(len(output["scenes"]))] if key else []
    return [int(p.stat().st_mtime) if p.is_file() else None for p in paths]


def fit_filter(path):
    """Klip tegak memenuhi layar; klip melebar ditampilkan utuh di atas latar buram supaya karakter tidak terpotong."""
    s = json.loads(video._run([video._bin("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=width,height:stream_side_data=rotation", "-of", "json", path]).stdout)["streams"][0]
    w, h = s["width"], s["height"]
    if any(abs(int(x.get("rotation", 0))) in (90, 270) for x in s.get("side_data_list", [])):
        w, h = h, w
    fill = f"scale={anim.W}:{anim.H}:force_original_aspect_ratio=increase,crop={anim.W}:{anim.H},setsar=1"
    if w / h <= 0.65:
        return fill
    # di antara hook (atas) dan subtitle (bawah)
    return (f"split[x][y];[x]{fill},gblur=sigma=40,eq=brightness=-0.12[bg];"
            f"[y]scale={anim.W}:900:force_original_aspect_ratio=decrease,setsar=1[fg];"
            "[bg][fg]overlay=(W-w)/2:860-h/2")


def probe(path):
    data = json.loads(video._run([video._bin("ffprobe"), "-v", "error", "-show_entries",
                                  "stream=codec_type:format=duration", "-of", "json", path]).stdout)
    kinds = {s.get("codec_type") for s in data.get("streams", [])}
    return float(data.get("format", {}).get("duration") or 0), "video" in kinds, "audio" in kinds


def speech_span(path, dur):
    """Perkiraan awal dan akhir suara di klip."""
    err = video._run([video._bin("ffmpeg"), "-hide_banner", "-nostats", "-i", path, "-vn", "-af",
                      "silencedetect=noise=-35dB:d=0.25", "-f", "null", "-"]).stderr
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    a = ends[0] if starts and ends and starts[0] <= 0.05 else 0.0
    b = starts[-1] if starts and (len(ends) < len(starts) or ends[-1] >= dur - 0.1) else dur
    return (a, b) if b - a > 0.5 else (0.0, dur)


def assemble(concept, name) -> dict:
    target, n = concept["duration"], len(concept["scenes"])
    per, ff = target / n, video._bin("ffmpeg")
    info = []
    for i in range(n):
        p = clip_path(concept["clip_key"], i)
        if not p.is_file():
            raise RuntimeError(f"Klip scene {i + 1} belum diunggah")
        dur, _, audio = probe(p)
        a, b = speech_span(p, dur) if audio else (0.0, dur)
        keep = min(dur, max(per, b + 0.25))  # buang ekor hening, jangan pernah memotong dialog
        info.append((p, audio, keep, a, min(b, keep)))
    total = sum(x[2] for x in info)
    speed = max(0.88, min(1.15, total / target))
    words, t = [], 0.0
    with tempfile.TemporaryDirectory(dir=config.VIDEO_DIR) as tmp:
        tmp, lst = Path(tmp), []
        for i, (p, audio, keep, a, b) in enumerate(info):
            part = tmp / f"p{i}.mkv"
            src = ["-i", p] if audio else ["-i", p, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            length = round(keep / speed * anim.FPS) / anim.FPS
            video._run([ff, "-y", "-v", "error", *src, "-map", "0:v:0", "-map", "0:a:0" if audio else "1:a:0",
                        "-vf", f"setpts=(PTS-STARTPTS)/{speed:.5f},fps={anim.FPS},"
                               f"{fit_filter(p)},tpad=stop_mode=clone:stop_duration=1",
                        "-af", f"asetpts=PTS-STARTPTS,atempo={speed:.5f},aresample=48000,"
                               "aformat=channel_layouts=stereo,apad",
                        "-frames:v", str(round(length * anim.FPS)), "-t", f"{length:.4f}",
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "14", "-pix_fmt", "yuv420p",
                        "-c:a", "pcm_s16le", part])
            lst.append(f"file 'p{i}.mkv'")
            text = " ".join(x["text"] for x in concept["scenes"][i]["lines"])
            pauses = [x - a for x in video._pauses(p) if a < x < b] if audio else []
            words.append([[w, t + (a + s) / speed, t + (a + e) / speed]
                          for w, s, e in video.estimate_words(text, b - a, pauses)])
            t += length
        (tmp / "list.txt").write_text("\n".join(lst), encoding="utf-8")
        joined = tmp / "joined.mkv"
        video._run([ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", tmp / "list.txt", "-c", "copy", joined])
        cues, start = [], 0.0
        for i, ws in enumerate(words):
            end = start + round(info[i][2] / speed * anim.FPS) / anim.FPS
            text = " ".join(x["text"] for x in concept["scenes"][i]["lines"])
            _, cs = video.timeline(text, ws, end)
            cs[0][0] = ws[0][1]                              # subtitle muncul saat mulai bicara
            cs[-1][1] = min(end, ws[-1][2] + 0.3)
            cues += cs
            start = end
        hook_end = min(3.0, t / 2)
        video.encode(_overlay(joined, cues, video.clean(concept.get("hook_text") or ""), hook_end, t),
                     joined, t, config.VIDEO_DIR / f"{name}.mp4")
    return {"video_file": f"{name}.mp4", "duration_sec": round(t, 1)}


def _overlay(path, cues, hook, hook_end, total):
    import subprocess
    from PIL import Image, ImageDraw
    size, n = anim.W * anim.H * 3, max(1, round(total * anim.FPS))
    p = subprocess.Popen([video._bin("ffmpeg"), "-v", "quiet", "-i", str(path), "-map", "0:v", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
    try:
        k = 0
        while len(buf := p.stdout.read(size)) == size:
            fr, t = Image.frombytes("RGB", (anim.W, anim.H), buf), k / anim.FPS
            if hook:
                anim._hook(fr, hook, t, hook_end)
            anim._subtitle(fr, cues, t, SUB_Y)
            ImageDraw.Draw(fr).rectangle((0, 0, anim.W * (k + 1) / n, 12), fill=anim.YELLOW)
            yield fr.tobytes()
            k += 1
    finally:
        p.kill()
        p.stdout.close()
        p.wait()


def handle_rakit(agent, task):
    from . import db
    concept = db.get_task(task["input"]["konsep_id"])["output"]
    return {**assemble(concept, f"task_{task['id']}"), "title": concept["title"], "duration": concept["duration"]}
