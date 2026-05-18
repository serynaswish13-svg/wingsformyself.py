#!/bin/bash
set -e

echo "=========================================="
echo "📦 Downloading static FFmpeg..."
echo "=========================================="

# Use a known working static build from GitHub (ffmpeg-static project)
# This is the same binary used by many Discord bots
FFMPEG_URL="https://github.com/eugeneware/ffmpeg-static/releases/download/v6.1.1/ffmpeg-linux-x64"

# Create bin directory if it doesn't exist
mkdir -p $HOME/bin

# Download the binary
curl -L -o $HOME/bin/ffmpeg $FFMPEG_URL

# Check if download succeeded (file size > 1MB)
if [ -f $HOME/bin/ffmpeg ] && [ $(stat -c%s $HOME/bin/ffmpeg) -gt 1000000 ]; then
    chmod +x $HOME/bin/ffmpeg
    export PATH="$HOME/bin:$PATH"
    echo "✅ FFmpeg installed at $(which ffmpeg)"
    ffmpeg -version | head -1
else
    echo "❌ Failed to download FFmpeg (file too small or missing)"
    # Fallback: try alternate URL
    echo "Trying alternate URL..."
    curl -L -o $HOME/bin/ffmpeg "https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz" --fail
    tar -xJf $HOME/bin/ffmpeg -C $HOME/bin/
    mv $HOME/bin/ffmpeg-master-latest-linux64-gpl/bin/ffmpeg $HOME/bin/
    chmod +x $HOME/bin/ffmpeg
    export PATH="$HOME/bin:$PATH"
    echo "✅ FFmpeg installed from fallback"
    ffmpeg -version | head -1
fi

echo "=========================================="
echo "🐍 Installing Python dependencies..."
echo "=========================================="

pip install --upgrade pip
pip install -r requirements.txt

echo "=========================================="
echo "✅ Build complete!"
echo "=========================================="