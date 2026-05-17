#!/bin/bash
set -e

echo "=========================================="
echo "📦 Downloading static FFmpeg..."
echo "=========================================="

# Download static FFmpeg binary (no apt-get, no root needed)
curl -L https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz | tar -xJ

# Find the extracted folder (name changes with version)
FFMPEG_DIR=$(find . -maxdepth 1 -type d -name "ffmpeg-*-static" | head -1)

if [ -n "$FFMPEG_DIR" ]; then
    # Copy ffmpeg binary to a location in PATH (Render has /usr/local/bin writable)
    cp "$FFMPEG_DIR/ffmpeg" /usr/local/bin/
    chmod +x /usr/local/bin/ffmpeg
    echo "✅ FFmpeg installed at $(which ffmpeg)"
    ffmpeg -version | head -1
else
    echo "❌ FFmpeg download failed"
    exit 1
fi

echo "=========================================="
echo "🐍 Installing Python dependencies..."
echo "=========================================="

pip install --upgrade pip
pip install -r requirements.txt

echo "=========================================="
echo "✅ Build complete!"
echo "=========================================="