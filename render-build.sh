#!/bin/bash
set -e

# Music needs FFmpeg. cogs/music.py looks for it on PATH, then in ~/bin.
mkdir -p "$HOME/bin"

echo "📦 Downloading FFmpeg..."
if ! curl -fL --retry 3 -o "$HOME/bin/ffmpeg" \
    https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/ffmpeg-linux-x64; then
    echo "Trying the backup download..."
    tmp=$(mktemp -d)
    curl -fL --retry 3 -o "$tmp/ffmpeg.tar.xz" \
        https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz
    tar -xJf "$tmp/ffmpeg.tar.xz" -C "$tmp"
    mv "$tmp"/ffmpeg-master-latest-linux64-gpl/bin/ffmpeg "$HOME/bin/ffmpeg"
    rm -rf "$tmp"
fi
chmod +x "$HOME/bin/ffmpeg"
"$HOME/bin/ffmpeg" -version | head -1   # fails the build if the download is broken

echo "🐍 Installing Python packages..."
pip install --upgrade pip
pip install -r requirements.txt
echo "✅ Build complete"
