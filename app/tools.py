"""Tools yang dipakai agent selain LLM (di sini: text-to-speech)."""
import base64
import wave

import httpx

from . import config, video


def _words(alignment: dict) -> list:
    """Waktu per huruf dari ElevenLabs -> daftar [kata, mulai, selesai]."""
    out, cur = [], None
    for ch, a, b in zip(alignment["characters"], alignment["character_start_times_seconds"],
                        alignment["character_end_times_seconds"]):
        if ch.isspace():
            cur = None
        elif cur is None:
            cur = [ch, a, b]
            out.append(cur)
        else:
            cur[0] += ch
            cur[2] = b
    return out


def text_to_speech(text: str, filename: str, target: int | None = None) -> dict:
    """Buat audio narasi di data/audio/. Hasil: audio_file, words, duration_sec.

    Pakai ElevenLabs kalau API key ada; kalau tidak, buat WAV hening supaya alur
    tetap bisa diuji. `target` (detik): tempo disesuaikan agar durasinya pas.
    """
    text = video.clean(text)
    if config.ELEVENLABS_API_KEY and config.ELEVENLABS_VOICE_ID:
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{config.ELEVENLABS_VOICE_ID}/with-timestamps"
        r = httpx.post(url, headers={"xi-api-key": config.ELEVENLABS_API_KEY},
                       json={"text": text, "model_id": config.ELEVENLABS_MODEL}, timeout=120)
        if r.is_error:
            raise RuntimeError(f"ElevenLabs HTTP {r.status_code}: {r.text[:500]}")
        data = r.json()
        try:
            words = _words(data["alignment"])
        except (KeyError, TypeError):  # suara tetap dipakai; waktu kata diperkirakan saat render
            words = []
        name = f"{filename}.mp3"
        path = config.AUDIO_DIR / name
        raw = config.AUDIO_DIR / f"{filename}.raw.mp3"
        raw.write_bytes(base64.b64decode(data["audio_base64"]))
        if target:
            tempo, dur = video.fit_audio(raw, path, target)
            words = [[w, round(a / tempo, 3), round(b / tempo, 3)] for w, a, b in words]
            raw.unlink()
        else:
            raw.replace(path)
            dur = round(video.duration(path), 1)
        return {"audio_file": name, "words": words, "duration_sec": dur}

    name = f"{filename}.wav"
    seconds = target or max(2, min(60, len(text.split()) // 2))
    rate = 16000
    with wave.open(str(config.AUDIO_DIR / name), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * rate * seconds)
    return {"audio_file": name, "words": [], "duration_sec": seconds}
