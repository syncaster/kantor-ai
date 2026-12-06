# Kantor AI — MVP

Tim "karyawan" AI yang bekerja berantai membuat konten video pendek,
dengan panel **Perlu keputusan kamu** untuk persetujuan manusia.

```
Dewi (Periset)  ──► [kamu pilih topik] ──► Agus (Penulis) ──► Sinta (Narator) ──► [kamu setujui suara] ──► Hendra (Editor) ──► [kamu setujui video] ──► siap diunggah
```

## Menjalankan

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

Buka http://localhost:8000 lalu klik **+ Mulai pipeline**.

Default-nya `LLM_PROVIDER=mock` (tanpa API key, output dummy). Untuk pakai AI sungguhan,
ubah `.env`:

| Provider | Isi |
|---|---|
| Claude | `LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY=...` |
| Gemini | `LLM_PROVIDER=gemini`, `GEMINI_API_KEY=...` |
| OpenAI | `LLM_PROVIDER=openai`, `OPENAI_API_KEY=...` |
| Suara | `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID` (kosong = audio hening dummy) |

Model juga bisa diganti lewat dropdown **LLM** di dashboard; pilihan itu disimpan dan mengalahkan `.env`.

Jadwal otomatis: `DAILY_RUN_HOUR=7` → pipeline dimulai sekali sehari setelah jam 07.00
dengan niche `DEFAULT_NICHE`. Kosongkan untuk mematikan.

## Struktur

```
app/
  config.py   - baca .env
  db.py       - SQLite: tabel agents, tasks, events
  llm.py      - panggilan Claude / Gemini / OpenAI / mock, output JSON
  tools.py    - text-to-speech ElevenLabs
  video.py    - waktu subtitle, tempo audio, render MP4 9:16 (butuh ffmpeg, atau isi FFMPEG_DIR)
  objek.py    - format objek berbicara: konsep, prompt Gemini/Flow, rakit klip unggahan
  anim.py     - animasi adegan sesuai topik (Pillow + font emoji Windows)
  agents.py   - definisi karyawan, handler tugas, PIPELINE (urutan + approval)
  worker.py   - loop: ambil task queued → jalankan → lanjut ke agent berikutnya
  main.py     - FastAPI: /api/state, /api/pipeline, approve/reject/retry
  static/index.html - dashboard (polling tiap 2 detik)
data/         - kantor.db + file audio (dibuat otomatis)
```

## Status tugas

`queued → running → needs_approval → done`  (atau `failed` / `rejected`, bisa **Ulangi**)

## Menambah karyawan baru

1. `agents.py` → tambah entri di `AGENTS`.
2. Tulis handler `(agent, task) -> dict`, lalu daftarkan di `HANDLERS`.
3. Atur urutannya di `PIPELINE` (contoh: `render_video` milik Hendra).
4. Tambahkan cabang di `build_next_input()` untuk meneruskan output ke langkah berikutnya.

## Langkah lanjutan

- Publisher (YouTube Data API / Repliz)
- Ganti worker thread dengan Celery/RQ + Redis kalau tugas makin banyak/paralel
- Status `break` di luar jam kerja agent (hemat token)
- UI kantor 3D (React Three Fiber) yang membaca `/api/state`
