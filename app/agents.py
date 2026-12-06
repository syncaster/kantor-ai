"""Definisi karyawan AI dan alur kerja (pipeline) antar-agent.

Untuk menambah karyawan baru:
  1. tambahkan entri di AGENTS
  2. tulis fungsi handler (input task -> output dict)
  3. daftarkan di HANDLERS dan atur urutannya di PIPELINE
"""
from . import config, db, llm, objek, tools, video

AGENTS = {
    "periset": {
        "name": "Dewi",
        "role": "Periset Tren",
        "system_prompt": (
            "Kamu Dewi, periset tren konten video pendek (Shorts/Reels/TikTok) di Indonesia. "
            "Kalau ada field objek, ide harus cocok diceritakan oleh benda yang hidup dan berbicara (pakai objek itu bila disebut). "
            "Beri 3 ide topik yang sedang/berpotensi ramai untuk niche yang diberikan. "
            'Format: {"ideas":[{"title":"...","hook":"kalimat pembuka 1 detik","reason":"..."}]}'
        ),
    },
    "penulis": {
        "name": "Agus",
        "role": "Penulis Naskah Shorts",
        "system_prompt": (
            "Kamu Agus, penulis naskah TikTok berbahasa Indonesia yang santai dan akurat. "
            "Field 'duration' adalah durasi video (detik) dan 'min_words'/'max_words' adalah batas jumlah kata "
            "field script; WAJIB dipatuhi. Aturan:\n"
            "1. Kalimat pertama script adalah HOOK lisan, maksimal 10 kata, langsung memancing rasa penasaran "
            "(pertanyaan mengejutkan, fakta yang melawan intuisi, atau 'kamu pasti pernah...'). "
            "Jangan menyapa dan jangan menjanjikan hal yang tidak dijawab di video.\n"
            "2. Lanjutkan 2-3 poin inti dengan kalimat pendek, simpan jawaban paling menarik di tengah atau akhir.\n"
            "3. Tutup dengan ajakan komentar atau follow yang singkat.\n"
            "4. script hanya teks yang dibacakan: tanpa markdown, emoji, atau petunjuk adegan. Tulis angka penting "
            "apa adanya, jangan mengarang data.\n"
            "hook_text adalah teks besar di layar 3 detik pertama, maksimal 6 kata, memperkuat hook dan bukan "
            "menyalinnya. caption adalah 1-2 kalimat caption TikTok yang memancing komentar, tanpa hashtag. "
            'Format: {"title":"...","hook_text":"...","script":"...","caption":"...","hashtags":["#..."]}'
        ),
    },
    "narator": {
        "name": "Sinta",
        "role": "Pengisi Suara",
        "system_prompt": "Kamu Sinta, pengisi suara. Kamu mengubah naskah menjadi audio narasi.",
    },
    "editor": {
        "name": "Hendra",
        "role": "Editor Video",
        "system_prompt": (
            "Kamu Hendra, editor motion graphic untuk TikTok. Kamu menerima daftar kalimat narasi. Buat tepat satu "
            "adegan animasi untuk SETIAP kalimat, urutannya sama. Adegan digambar dengan emoji, jadi pilih emoji "
            "yang konkret dan benar-benar menggambarkan isi kalimat itu (bukan sekadar hiasan). Jenis adegan (type):\n"
            "- focus: satu objek besar (items 1-3; yang pertama utama), motion: pulse|shake|spin|float\n"
            "- flow: proses/sebab-akibat berurutan (2-3 items)\n"
            "- compare: membandingkan dua hal, mitos vs fakta (2 items)\n"
            "- list: menyebut beberapa hal (2-4 items)\n"
            "- orbit: satu pusat dan hal-hal di sekitarnya (3-4 items, pertama pusat)\n"
            "- scan: objek yang dianalisis/dipindai/diteliti (1 item)\n"
            "- stat: angka penting yang ADA di kalimat (1 item + value, maksimal 12 karakter)\n"
            "- rain: sesuatu yang banyak/ramai (1-3 items)\n"
            "- transform: sesuatu berubah menjadi hal lain (2 items: sebelum, sesudah)\n"
            "Variasikan jenisnya, jangan pakai jenis yang sama berturut-turut. Adegan pertama (hook) harus paling "
            "mencolok. label adalah 1-3 kata Bahasa Indonesia, boleh kosong. Satu emoji per item. "
            'Format: {"scenes":[{"type":"...","motion":"...","value":"","items":[{"emoji":"...","label":"..."}]}]}'
        ),
    },
}


# ---------- handler tiap jenis tugas ----------
def handle_riset_topik(agent, task):
    return llm.chat_json(agent["system_prompt"], {"task": "riset_topik", **task["input"]})


WORDS_PER_SEC = 2.3  # kecepatan bicara; sisa selisihnya dirapikan lewat tempo audio


def handle_tulis_naskah(agent, task):
    dur = task["input"].get("duration") or config.DEFAULT_DURATION
    goal = dur * WORDS_PER_SEC
    payload = {"task": "tulis_naskah", **task["input"], "duration": dur,
               "min_words": round(goal * 0.92), "max_words": round(goal * 1.06)}
    best, gap = None, None
    for _ in range(3):
        out = llm.chat_json(agent["system_prompt"], payload)
        if not isinstance(out.get("script"), str) or not out.get("title"):
            continue
        n = len(video.clean(out["script"]).split())
        if best is None or abs(n - goal) < gap:
            best, gap = out, abs(n - goal)
        if config.LLM_PROVIDER == "mock" or payload["min_words"] <= n <= payload["max_words"]:
            break
        payload = {**payload, "previous_script": out["script"],
                   "revision": f"Script tadi {n} kata. Tulis ulang menjadi {payload['min_words']}-{payload['max_words']} kata."}
    if best is None:
        raise RuntimeError("Naskah dari LLM tidak lengkap")
    # batas yang masih bisa dirapikan lewat tempo; dicek sebelum kuota suara terpakai
    if config.LLM_PROVIDER != "mock" and gap > goal * 0.15:
        raise RuntimeError(f"Panjang naskah tidak cocok untuk {dur} detik, coba Ulangi")
    return {**best, "duration": dur}


def handle_voiceover(agent, task):
    i = task["input"]
    audio = tools.text_to_speech(i["script"], f"task_{task['id']}", i.get("duration"))
    return {**audio, "title": i.get("title"), "script": i["script"],
            "hook_text": i.get("hook_text"), "duration": i.get("duration")}


def handle_render_video(agent, task):
    i = task["input"]
    board = llm.chat_json(agent["system_prompt"], {
        "task": "storyboard", "title": i.get("title"), "sentences": video.sentences(i["script"])}).get("scenes")
    if not isinstance(board, list) or not board:
        raise RuntimeError("Storyboard dari LLM kosong, coba Ulangi")
    result = video.render(i["audio_file"], i["script"], board, f"task_{task['id']}",
                          hook_text=i.get("hook_text") or i.get("title") or "", words=i.get("words"), seed=task["id"])
    return {**result, "title": i.get("title"), "storyboard": board}


HANDLERS = {
    "riset_topik": handle_riset_topik,
    "tulis_naskah": handle_tulis_naskah,
    "voiceover": handle_voiceover,
    "render_video": handle_render_video,
    "konsep_objek": objek.handle_konsep,
    "rakit_objek": objek.handle_rakit,
}

# Alur: setelah task tipe X selesai (atau disetujui), buat task berikutnya.
# needs_approval=True -> berhenti di panel "Perlu keputusan kamu" dulu.
PIPELINE = {
    "riset_topik": {"agent": "periset", "needs_approval": True, "next": "tulis_naskah"},
    "tulis_naskah": {"agent": "penulis", "needs_approval": False, "next": "voiceover"},
    "voiceover": {"agent": "narator", "needs_approval": True, "next": "render_video"},
    "render_video": {"agent": "editor", "needs_approval": True, "next": None},
    # format objek berbicara: konsep "disetujui" setelah semua klip diunggah
    "konsep_objek": {"agent": "penulis", "needs_approval": True, "next": "rakit_objek"},
    "rakit_objek": {"agent": "editor", "needs_approval": True, "next": None},
}


def next_type(task):
    if task["type"] == "riset_topik" and task["input"].get("objek") is not None:
        return "konsep_objek"
    return PIPELINE[task["type"]]["next"]


def build_next_input(task, choice=None):
    """Ubah output task sebelumnya menjadi input task berikutnya."""
    out = task["output"]
    if task["type"] == "riset_topik":
        ideas = out["ideas"]
        idx = choice if choice is not None and 0 <= choice < len(ideas) else 0
        return {"topic": ideas[idx], "niche": task["input"].get("niche"),
                "duration": task["input"].get("duration") or config.DEFAULT_DURATION,
                **({"objek": task["input"]["objek"]} if task["input"].get("objek") is not None else {})}
    if task["type"] == "tulis_naskah":
        return {k: out.get(k) for k in ("title", "script", "hook_text", "duration")}
    if task["type"] == "konsep_objek":
        return {"konsep_id": task["id"]}
    if task["type"] == "voiceover":
        return {k: out.get(k) for k in ("audio_file", "title", "script", "hook_text", "words")}
    return {}


def seed_agents():
    for key, a in AGENTS.items():
        db.upsert_agent(key, a["name"], a["role"], a["system_prompt"])


def start_pipeline(niche: str, duration: int | None = None, objek_opts: dict | None = None) -> int:
    duration = duration or config.DEFAULT_DURATION
    tid = db.create_task("periset", "riset_topik", {"niche": niche, "duration": duration,
                         **({"objek": objek_opts} if objek_opts is not None else {})})
    db.log_event(None, f"Pipeline baru dimulai ({duration} detik) untuk niche: {niche}")
    return tid
