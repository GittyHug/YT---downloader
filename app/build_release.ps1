# Builds YT Downloader and packs a release zip that includes FFmpeg.
#
# Before running:
#   1. Put ffmpeg.exe and ffprobe.exe in a folder called "vendor" in the project.
#   2. Run from the project folder:
#        powershell -ExecutionPolicy Bypass -File .\build_release.ps1

$ErrorActionPreference = "Stop"

$version = "2.1"
$name = "YT-Downloader-v$version-windows"
$out = "release\$name"

Write-Host "Cleaning old builds..."
Remove-Item build, dist, release -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item "YT Downloader.spec" -Force -ErrorAction SilentlyContinue

Write-Host "Building the exe..."
pyinstaller --clean --onefile --windowed --collect-all customtkinter `
    --icon assets/icon.ico --add-data "assets/icon.ico;assets" `
    --name "YT Downloader" main.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed. Fix the error above and run this again." }

Write-Host "Packing the release folder..."
New-Item -ItemType Directory -Force $out | Out-Null
Copy-Item "dist\YT Downloader.exe" $out

foreach ($f in "ffmpeg.exe", "ffprobe.exe") {
    if (Test-Path "vendor\$f") {
        Copy-Item "vendor\$f" $out
    } else {
        Write-Warning "vendor\$f was not found. The zip will NOT include it."
    }
}

foreach ($f in "README.md", "LICENSE", "THIRD-PARTY-NOTICES.txt") {
    if (Test-Path $f) {
        Copy-Item $f $out
    } else {
        Write-Warning "$f was not found, skipping it."
    }
}

Write-Host "Zipping..."
Compress-Archive -Path "$out\*" -DestinationPath "release\$name.zip" -Force

Write-Host ""
Write-Host "Done. Your release file is: release\$name.zip"