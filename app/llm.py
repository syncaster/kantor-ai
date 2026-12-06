"""Panggilan LLM via HTTP langsung (tanpa SDK) supaya provider mudah diganti.

Semua agent diminta menjawab JSON; fungsi chat_json() mem-parse hasilnya.
"""
import json
import re

import httpx

from . import config

TIMEOUT = httpx.Timeout(120.0)

def _check(r: httpx.Response) -> None:
    """Seperti raise_for_status, tapi ikut menampilkan isi pesan error dari API."""
    if r.is_error:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:500]}")

def _anthropic(system: str, user: str) -> str:
    r = httpx.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": config.ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": config.ANTHROPIC_MODEL,
            "max_tokens": 8000,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        },
        timeout=TIMEOUT,
    )
    _check(r)
    return "".join(b.get("text", "") for b in r.json()["content"] if b.get("type") == "text")


def _openai(system: str, user: str) -> str:
    r = httpx.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
        json={
            "model": config.OPENAI_MODEL,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
        },
        timeout=TIMEOUT,
    )
    _check(r)
    return r.json()["choices"][0]["message"]["content"]


def _gemini(system: str, user: str) -> str:
    r = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent",
        headers={"x-goog-api-key": config.GEMINI_API_KEY},
        json={
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        },
        timeout=TIMEOUT,
    )
    _check(r)
    data = r.json()
    candidates = data.get("candidates") or [{}]
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text:
        reason = candidates[0].get("finishReason") or data.get("promptFeedback", {}).get("blockReason")
        raise RuntimeError(f"Gemini tidak mengembalikan teks (alasan: {reason})")
    return text


def _mock(system: str, user: str) -> str:
    """Jawaban dummy agar alur bisa diuji tanpa API key."""
    data = json.loads(user)
    task = data.get("task")
    if task == "riset_topik":
        niche = data.get("niche", "sains")
        return json.dumps({"ideas": [
            {"title": "Kenapa baterai HP cepat panas?", "hook": "HP kamu kayak kompor? Ini sebabnya.",
             "reason": f"Pencarian tinggi, cocok untuk niche {niche}"},
            {"title": "Kenapa langit berwarna biru?", "hook": "Langit itu sebenarnya tidak biru...",
             "reason": "Evergreen, gampang divisualkan"},
            {"title": "Apa yang terjadi kalau tidak tidur 3 hari?", "hook": "Hari ketiga, otakmu mulai berhalusinasi.",
             "reason": "Rasa penasaran tinggi"},
        ]})
    if task == "konsep_objek":
        names = ["Otak", "Ponsel"][:data["character_count"]]
        return json.dumps({
            "title": "Otak vs Ponsel", "synopsis": "Otak protes karena Ponsel dipakai semalaman.",
            "hook_text": "Otakmu lagi protes!", "caption": "Kamu tim begadang?", "hashtags": ["#otak", "#faktaunik"],
            "environment": "A cozy bedroom at night with warm lamp light.",
            "characters": [{"name": n, "look": f"A small round {n} character, big eyes", "voice": "Adult, medium pitch.",
                            "personality": "funny"} for n in names],
            "scenes": [{"title": f"Bagian {i + 1}", "action": "They argue.", "expression": "Angry", "camera": "Medium shot",
                        "lines": [{"speaker": names[i % len(names)], "text": "Woi, matikan layarnya! Aku capek begadang terus tiap malam."}]}
                       for i in range(data["scene_count"])]})
    if task == "storyboard":
        kinds = ["scan", "focus", "flow", "compare", "list", "orbit", "stat", "rain", "transform"]
        icons = [{"emoji": e, "label": n} for e, n in (("🔋", "Baterai"), ("🔥", "Panas"), ("📱", "Ponsel"), ("⚡", "Listrik"))]
        return json.dumps({"scenes": [{"type": kinds[i % 9], "motion": "shake", "value": "45°C", "items": icons}
                                      for i, _ in enumerate(data["sentences"])]})
    if task == "tulis_naskah":
        t = data["topic"]["title"]
        return json.dumps({
            "title": t,
            "script": f"{data['topic'].get('hook', '')} {t} Jawabannya ada di reaksi kimia di dalam "
                      "baterai lithium-ion. Saat mengisi daya atau main game berat, ion bergerak cepat "
                      "dan menghasilkan panas. Tips: lepas casing saat mengecas dan hindari main game "
                      "sambil mengecas. Follow untuk fakta sains kilat lainnya!",
            "hook_text": "HP kamu bisa meledak?",
            "caption": "HP kamu sering panas juga? Tulis di komentar!",
            "hashtags": ["#sains", "#faktaunik", "#shorts"],
        })
    return json.dumps({"ok": True})


PROVIDERS = {"anthropic": _anthropic, "openai": _openai, "gemini": _gemini, "mock": _mock}


# Pilihan di dropdown dashboard; model dari .env selalu ikut ditampilkan.
MODELS = {
    "gemini": ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash",
               "gemini-3.8-flash"],
    "anthropic": ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"],
    "openai": ["gpt-4o-mini"],
}
LABELS = {"gemini": "Gemini", "anthropic": "Claude", "openai": "OpenAI"}
_ENV_MODELS = {p: getattr(config, f"{p.upper()}_MODEL") for p in MODELS}


def current() -> str:
    p = config.LLM_PROVIDER
    return f"{p}:{getattr(config, p.upper() + '_MODEL')}" if p in MODELS else p


def choices() -> list:
    out = []
    for p, models in MODELS.items():
        has_key = bool(getattr(config, f"{p.upper()}_API_KEY").strip())
        for m in dict.fromkeys([_ENV_MODELS[p], *models]):
            out.append({"id": f"{p}:{m}", "group": LABELS[p], "label": m, "ready": has_key})
    return out + [{"id": "mock", "group": "Uji coba", "label": "mock (data contoh, tanpa AI)", "ready": True}]


def select(choice) -> bool:
    """Pakai model pilihan; False kalau tidak dikenal atau API key-nya kosong."""
    if not any(c["id"] == choice and c["ready"] for c in choices()):
        return False
    provider, _, model = choice.partition(":")
    if model:
        setattr(config, f"{provider.upper()}_MODEL", model)
    config.LLM_PROVIDER = provider
    return True


def _parse_json(text: str) -> dict:
    text = text.strip()
    # buang code fence ```json ... ``` kalau ada
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def chat_json(system: str, payload: dict) -> dict:
    fn = PROVIDERS.get(config.LLM_PROVIDER)
    if fn is None:
        raise ValueError(f"LLM_PROVIDER tidak dikenal: {config.LLM_PROVIDER}")
    system = system + "\n\nSELALU jawab HANYA dengan satu objek JSON valid, tanpa teks lain."
    raw = fn(system, json.dumps(payload, ensure_ascii=False))
    return _parse_json(raw)
