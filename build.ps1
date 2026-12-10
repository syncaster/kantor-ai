# Bangun paket rilis Windows: dist\KantorAI-<versi>-windows.zip
#   .\build.ps1                         # versi "dev", ffmpeg diunduh otomatis (build essentials gyan.dev)
#   .\build.ps1 -Version v1.0.0 -FfmpegDir C:\ffmpeg\bin
#   .\build.ps1 -Python C:\Users\nama\miniconda3\python.exe   # kalau "python" di PowerShell tidak ditemukan
# Memakai virtualenv terpisah (.venv-build) supaya Python utama tidak berubah.
param(
    [string]$Version = "dev",
    [string]$FfmpegDir = "",
    [string]$Python = "python"
)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root
$build = Join-Path $root "build"
$dist = Join-Path $root "dist"
$app = Join-Path $dist "KantorAI"
New-Item -ItemType Directory -Force $build, $dist | Out-Null

# 1. Lingkungan build
$venv = Join-Path $root ".venv-build"
$py = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $py)) { & $Python -m venv $venv; if ($LASTEXITCODE) { throw "Gagal membuat venv" } }
& $py -m pip install --quiet --upgrade pip
& $py -m pip install --quiet -r requirements.txt pyinstaller
if ($LASTEXITCODE) { throw "Gagal memasang dependensi" }

# 2. ffmpeg + ffprobe
if (-not $FfmpegDir) {
    $ffZip = Join-Path $build "ffmpeg-essentials.zip"
    $ffOut = Join-Path $build "ffmpeg"
    if (-not (Test-Path $ffOut)) {
        Write-Host "Mengunduh ffmpeg..."
        Invoke-WebRequest "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $ffZip
        Expand-Archive $ffZip $ffOut
    }
    $FfmpegDir = (Get-ChildItem $ffOut -Recurse -Filter ffmpeg.exe | Select-Object -First 1).DirectoryName
}
$ffLicense = Get-ChildItem (Split-Path $FfmpegDir) -Filter "LICENSE*" -ErrorAction SilentlyContinue | Select-Object -First 1

# 3. PyInstaller (folder, bukan satu file: start lebih cepat dan jarang dicurigai antivirus)
if (Test-Path $app) { Remove-Item -Recurse -Force $app }
# Python conda/miniconda menyimpan DLL (libffi, sqlite) di Library\bin dan hasil .exe-nya gagal jalan.
if (Test-Path (Join-Path (& $py -c "import sys; print(sys.base_prefix)") "conda-meta")) {
    throw "Python conda tidak bisa dipakai untuk build. Pakai Python resmi, mis.: uv python install 3.13, lalu " +
          ".\build.ps1 -Python (uv python find 3.13). Hapus folder .venv-build dulu."
}
& $py -m PyInstaller (Join-Path $root "run.py") --name KantorAI --onedir --console --noconfirm `
    --icon (Join-Path $root "assets\logo.png") `
    --add-data "$(Join-Path $root 'app\static');app\static" `
    --collect-submodules uvicorn `
    --distpath $dist --workpath (Join-Path $build "work") --specpath $build
if ($LASTEXITCODE) { throw "PyInstaller gagal" }

# 4. File pendamping di samping KantorAI.exe
Copy-Item (Join-Path $root ".env.example") $app
Copy-Item (Join-Path $root "packaging\BACA-SAYA.txt") $app
Copy-Item -Recurse (Join-Path $root "assets") (Join-Path $app "assets")
$ff = New-Item -ItemType Directory -Force (Join-Path $app "ffmpeg")
Copy-Item (Join-Path $FfmpegDir "ffmpeg.exe"), (Join-Path $FfmpegDir "ffprobe.exe") $ff
if ($ffLicense) { Copy-Item $ffLicense.FullName (Join-Path $ff "LICENSE.txt") }

# 5. ZIP
$zip = Join-Path $dist "KantorAI-$Version-windows.zip"
if (Test-Path $zip) { Remove-Item -Force $zip }
Compress-Archive -Path $app -DestinationPath $zip -CompressionLevel Optimal
Write-Host "Selesai: $zip ($([math]::Round((Get-Item $zip).Length / 1MB)) MB)"
