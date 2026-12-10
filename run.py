"""Peluncur Kantor AI: dipakai sebagai titik masuk KantorAI.exe (juga bisa: python run.py).

Membuat .env dari .env.example kalau belum ada, menyalakan server di port kosong
mulai 8000, lalu membuka dashboard di browser. Tutup jendela ini untuk mematikan.
"""
import os
import shutil
import socket
import sys
import threading
import traceback
import webbrowser
from pathlib import Path


def base_dir() -> Path:
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


def free_port(start=8000, tries=20) -> int:
    for port in range(start, start + tries):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"Port {start}-{start + tries - 1} terpakai semua")


def main():
    base = base_dir()
    env, example = base / ".env", base / ".env.example"
    if not env.exists() and example.exists():
        shutil.copy(example, env)
        print(f"File pengaturan dibuat: {env}\nIsi API key di file itu (buka dengan Notepad), lalu jalankan ulang.\n")

    import uvicorn

    from app.main import app

    port = free_port()
    url = f"http://127.0.0.1:{port}"
    print("=" * 56)
    print(f"  Kantor AI berjalan di {url}")
    print("  Biarkan jendela ini terbuka. Tutup untuk mematikan.")
    print("=" * 56)
    if not os.getenv("KANTOR_NO_BROWSER"):  # untuk uji otomatis
        threading.Timer(1.5, webbrowser.open, [url]).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        input("\nKantor AI gagal berjalan. Tekan Enter untuk menutup...")
