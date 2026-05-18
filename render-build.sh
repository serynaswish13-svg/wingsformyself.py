#!/bin/bash
set -e

echo "=========================================="
echo "📦 Downloading static FFmpeg..."
echo "=========================================="

# Create the directory in your project's working directory
mkdir -p $HOME/bin

# Download and extract into that directory
curl -L https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz | tar -xJ -C $HOME/bin

# Find the extracted folder
FFMPEG_DIR=$(find $HOME/bin -maxdepth 1 -type d -name "ffmpeg-*-static" | head -1)

if [ -n "$FFMPEG_DIR" ]; then
    # Move the binary to $HOME/bin
    mv "$FFMPEG_DIR/ffmpeg" $HOME/bin/
    chmod +x $HOME/bin/ffmpeg
    export PATH="$HOME/bin:$PATH"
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