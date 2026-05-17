#!/bin/bash

# Exit on error
set -e

echo "=========================================="
echo "🔧 Installing FFmpeg..."
echo "=========================================="
apt-get update && apt-get install -y ffmpeg

echo "=========================================="
echo "🦕 Installing Deno (required for yt-dlp)..."
echo "=========================================="
curl -fsSL https://deno.land/install.sh | sh
export DENO_INSTALL="/opt/render/.deno"
export PATH="$DENO_INSTALL/bin:$PATH"

# Verify Deno installation
deno --version

echo "=========================================="
echo "🐍 Installing Python dependencies..."
echo "=========================================="
pip install --upgrade pip
pip install -r requirements.txt

echo "=========================================="
echo "✅ Build complete!"
echo "=========================================="