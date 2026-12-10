import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Versi .exe (PyInstaller): .env, data/, assets/ dan ffmpeg/ ada di samping KantorAI.exe,
# sedangkan file dashboard ikut dibungkus di dalam paket (RES_DIR).
FROZEN = getattr(sys, "frozen", False)
BASE_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
RES_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
load_dotenv(BASE_DIR / ".env")
# Perbaikan conda di Windows: SSL_CERT_FILE kadang menunjuk ke file yang tidak ada.
# Kalau begitu, arahkan ke lokasi yang benar atau hapus agar httpx pakai sertifikat bawaannya.
_cert = os.environ.get("SSL_CERT_FILE")
if _cert and not os.path.isfile(_cert):
    _alt = os.path.join(os.environ.get("CONDA_PREFIX", ""), "Library", "ssl", "cacert.pem")
    if os.path.isfile(_alt):
        os.environ["SSL_CERT_FILE"] = _alt
    else:
        os.environ.pop("SSL_CERT_FILE", None)

DATA_DIR = BASE_DIR / "data"
# Logo/watermark di pojok kanan bawah semua video. Hapus file-nya untuk mematikan.
LOGO_FILE = BASE_DIR / "assets" / "logo.png"
LOGO_WIDTH = 0.20   # lebar logo = 20% lebar video
LOGO_MARGIN = 40    # jarak dari tepi kanan dan bawah (px)
AUDIO_DIR = DATA_DIR / "audio"
DB_PATH = DATA_DIR / "kantor.db"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
VIDEO_DIR = DATA_DIR / "video"
VIDEO_DIR.mkdir(parents=True, exist_ok=True)
CLIP_DIR = DATA_DIR / "clips"
CLIP_DIR.mkdir(parents=True, exist_ok=True)
FFMPEG_DIR = os.getenv("FFMPEG_DIR", "").strip()

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "mock").lower()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
# Agus membuat gambar & klip scene otomatis (format objek berbicara) dengan GEMINI_API_KEY yang sama.
GEMINI_IMAGE_MODEL = os.getenv("GEMINI_IMAGE_MODEL", "gemini-nano-banana-2.1")
GEMINI_VIDEO_MODEL = os.getenv("GEMINI_VIDEO_MODEL", "gemini-omni-1.2-flash")
# Tombol "Buat otomatis (API)" hanya muncul kalau ini true (butuh billing aktif di Google AI Studio).
AUTO_CLIP_API = os.getenv("AUTO_CLIP_API", "false").strip().lower() in ("1", "true", "ya", "yes")
# Folder unduhan browser; gambar/klip dari Gemini & Flow diambil otomatis dari sini.
DOWNLOADS_DIR = Path(os.getenv("DOWNLOADS_DIR", "").strip() or Path.home() / "Downloads")

ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "")
ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2")

_hour = os.getenv("DAILY_RUN_HOUR", "").strip()
DAILY_RUN_HOUR = int(_hour) if _hour.isdigit() else None
DEFAULT_NICHE = os.getenv("DEFAULT_NICHE", "sains populer untuk anak muda Indonesia")

DURATIONS = (25, 30, 45)  # pilihan durasi video (detik)
_dur = os.getenv("DEFAULT_DURATION", "").strip()
DEFAULT_DURATION = int(_dur) if _dur.isdigit() and int(_dur) in DURATIONS else 30
