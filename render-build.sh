#!/bin/bash
set -e

echo "=========================================="
echo "📦 Downloading static FFmpeg..."
echo "=========================================="

# Use a reliable GitHub release for static FFmpeg
FFMPEG_URL="https://github.com/shaka-project/static-ffmpeg-binaries/releases/download/v6.0/ffmpeg-static-linux-x64"

# Create a directory in the user's home for binaries
mkdir -p $HOME/bin

# Download the binary
curl -L -o $HOME/bin/ffmpeg $FFMPEG_URL

# Make it executable
chmod +x $HOME/bin/ffmpeg

# Add to PATH (Render already includes $HOME/bin in the PATH)
export PATH="$HOME/bin:$PATH"

echo "✅ FFmpeg installed at $(which ffmpeg)"
ffmpeg -version | head -1

echo "=========================================="
echo "🐍 Installing Python dependencies..."
echo "=========================================="

pip install --upgrade pip
pip install -r requirements.txt

echo "=========================================="
echo "✅ Build complete!"
echo "=========================================="